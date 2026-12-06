package dev.aresos.shell;

import com.google.gson.*;
import com.google.gson.stream.JsonReader;
import com.google.gson.stream.JsonToken;
import dev.aresos.config.SystemInfo;
import java.io.IOException;
import java.io.StringReader;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.ByteBuffer;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

/**
 * The mod side of aresos-shell (docs/design/OS-BASE.md Appendix B1, and docs/design/HUB.md 3.8 for 1.1): a client
 * of the AresOS app helper on a private Unix socket. It only ever names app IDs; the helper owns every launch
 * definition, so the Linux mod never runs a command itself. One background thread connects, says hello, lists apps
 * and then reads replies and events, reconnecting with backoff when the helper is missing or restarts.
 *
 * Minor 1 adds catalogue details, paging and refresh. Minor 2 adds home_state, shell_search and the world screen
 * hint. Minor 3 adds the running-window snapshot and activation of existing app windows.
 * Listeners only ever get a complete app list.
 */
public final class ShellClient implements AutoCloseable {
    public static final int MAJOR = 1;
    public static final int MINOR = 3;
    /** The client's own version. hello carries it; later messages carry the minor the helper agreed to. */
    public static final String PROTOCOL = protocol(MINOR);
    public static final int MAX_MESSAGE = 64 * 1024;
    /** A list the helper changes between two pages is started over this often; then the old list is kept. */
    public static final int LIST_RESTARTS = 3;
    /** Bounds of one list, far above the about 200 programs of a real system: a helper that pages forever is cut off. */
    public static final int MAX_PAGES = 64;
    public static final int MAX_APPS = 1024;
    /** Wayland app_id and X11 class of the desktop window, so the helper can hand focus back to it. */
    public static final String DESKTOP_APP_ID = "aresos-desktop";
    /** {@code open_app}'s "screen" for the screen that shows the world (1.2, docs/design/LAPTOP-HOME.md section 5). */
    public static final String SCREEN_WORLD = "world";
    // app_details, apps_changed and list_paging are 1.1's, shell_covered is package 40's, shell_search 1.2's
    // (package 53d). The helper sends an event only to a client that offered its name, so the events must be offered;
    // none is required, which keeps a 1.0 helper compatible.
    static final List<String> CAPABILITIES = List.of("list_apps", "open_app", "app_state", "shell_focus",
            "world_ready", "heartbeat", "windows", "app_details", "apps_changed", "list_paging", "shell_covered",
            "home_state", "shell_search", "apps_state", "activate_app", "world_picked", "settings");
    static final List<String> REQUIRES = List.of("list_apps", "open_app");
    private static final Gson JSON = new Gson();
    private static final System.Logger LOG = System.getLogger("aresos");

    /** One listed program. {@code system} is null when the helper speaks 1.0, which says nothing more about it. */
    public record App(String id, String name, boolean available, String reason, SystemInfo system) {
        public App(String id, String name, boolean available, String reason) { this(id, name, available, reason, null); }
    }
    /** A complete listing carries its protocol meaning with it, including across later reconnects. */
    public record AppList(List<App> apps, boolean detailed) {
        public AppList { apps = List.copyOf(apps); }
    }
    public record Focus(boolean foreground, String reason, String appId, boolean activated) { }
    public record Launch(String requestId, String launchId, String state) { }
    public record AppWindows(int windows, boolean active, boolean hidden) { }
    public record OpenAppsSnapshot(Map<String, AppWindows> windows, OpenAppsColour colour) {
        private static final OpenAppsSnapshot EMPTY = new OpenAppsSnapshot(Map.of(), OpenAppsColour.WHITE);
    }
    public record SettingView(boolean available, boolean pictureEnabled, boolean colourEnabled,
                              OpenAppsColour colour, boolean saving, String homeMessage) {
        public static final SettingView UNAVAILABLE = new SettingView(false, false, false, OpenAppsColour.WHITE, false, null);
    }
    static final Duration SETTING_TIMEOUT = Duration.ofSeconds(90);
    private static final int SETTING_RESULT_CHARS = 400;
    private static final String UNCONFIRMED = "The change could not be confirmed.";

    /** A settings pick is sent at most once, on the connection that admitted it. */
    private static final class SettingPick {
        final String id, name;
        final OpenAppsColour colour;
        ScheduledFuture<?> deadline;
        boolean accepted;
        boolean answered;

        SettingPick(String id, String name, OpenAppsColour colour) {
            this.id = id;
            this.name = name;
            this.colour = colour;
        }

        boolean home() { return colour == null; }
    }
    public enum State { STARTING, CONNECTED, UNAVAILABLE, INCOMPATIBLE, CLOSED }
    public record Status(State state, String detail) { }
    public record Settings(Duration replyTimeout, Duration openTimeout, Duration heartbeat, Duration firstRetry,
                           Duration maxRetry, Duration relistInterval) {
        /** The open timeout outlasts the helper's 30-second window wait, so a launch never hangs. */
        public static final Settings DEFAULT = new Settings(Duration.ofSeconds(5), Duration.ofSeconds(45),
                Duration.ofSeconds(5), Duration.ofMillis(500), Duration.ofSeconds(10));

        /** After apps_changed the client lists again at most once every two seconds (HUB.md 3.8). */
        public Settings(Duration replyTimeout, Duration openTimeout, Duration heartbeat, Duration firstRetry,
                        Duration maxRetry) {
            this(replyTimeout, openTimeout, heartbeat, firstRetry, maxRetry, Duration.ofSeconds(2));
        }
    }

    /** Callbacks run on the client's background thread. */
    public interface Listener {
        /** A complete list: after connecting and after every apps_changed. Never a part of one. */
        default void apps(List<App> apps) { }
        default void catalogue(AppList listed) { apps(listed.apps()); }
        default void focus(Focus focus) { }
        default void status(Status status) { }
        /** Without window tracking an open already counted as done; the helper reported its failure afterwards. */
        default void launchFailed(String appId, String requestId, ShellException error) { }
        /**
         * A maximized or fullscreen window hides the desktop window on its screen (package 40), or no longer does.
         * Called on every change, and with false when the connection ends: a helper that is gone covers nothing.
         */
        default void covered(boolean covered) { }
        /** Super was pressed (package 53d, {@code shell_search}): open the search over the world, if now is a good moment. */
        default void search() { }
    }

    /** A refusal carrying the helper's stable error code (B1), such as unknown_app, unavailable or no_window. */
    public static final class ShellException extends IOException {
        private final String code;

        public ShellException(String code, String message) {
            super(message);
            this.code = code;
        }

        public String code() { return code; }
    }

    private static final class PendingOpen {
        private final String id, appId;
        /** Where the app should open ({@link #SCREEN_WORLD}), or null for where the pointer is. Kept for every resend. */
        private final String screen;
        private final boolean bringBack;
        private final CompletableFuture<Launch> future;
        // Writer-owned: publication callbacks can queue a normal send before startup queues its replay.
        private Connection lastSent;
        /** The helper started the program and waits for its window: a deadline after this is no missing answer. */
        private volatile boolean starting;

        PendingOpen(String id, String appId, String screen, boolean bringBack, CompletableFuture<Launch> future) {
            this.id = id;
            this.appId = appId;
            this.screen = screen;
            this.bringBack = bringBack;
            this.future = future;
        }
        String id() { return id; }
        String appId() { return appId; }
        CompletableFuture<Launch> future() { return future; }
    }

    private final Path socket;
    private final String instance;
    private final String nonce;
    private final String configProblem;
    private final Settings settings;
    private final Duration settingTimeout;
    private final String session;
    private final AtomicLong ids = new AtomicLong();
    private final List<Listener> listeners = new CopyOnWriteArrayList<>();
    private final Map<String, PendingOpen> opens = new ConcurrentHashMap<>();
    private final CompletableFuture<AppList> firstAttempt = new CompletableFuture<>();
    private final Map<String, PendingOpen> watching = new ConcurrentHashMap<>();
    // Writes can block when the helper stops reading, so they get their own thread; the watchdog never writes,
    // so it can always notice a stalled write and close the connection, which unblocks the writer.
    private final ExecutorService writer = Executors.newSingleThreadExecutor(
            task -> Thread.ofPlatform().daemon().name("aresos-shell-writer").unstarted(task));
    private final ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor(
            task -> Thread.ofPlatform().daemon().name("aresos-shell-watchdog").unstarted(task));
    private volatile Status status = new Status(State.STARTING, "connecting to the app helper");
    private volatile AppList catalogue = new AppList(List.of(), false);
    private volatile Connection connection;
    private volatile Connection attempt;
    private final Object settingLock = new Object();
    // Keep the last home answer while screens close and while the helper reconnects.
    private String homeMessage;
    private boolean homeSaved;
    private boolean homeSaving;
    private volatile boolean windows;
    // Reader thread only: what the helper last said about covering. Every connection starts uncovered.
    private boolean covered;
    // Guarded by listeners: the common initializer starts the helper before the client initializer can subscribe.
    private Focus lastFocus;
    private volatile String world;
    private volatile HomeState home;
    private volatile boolean homeSupported;
    private final AtomicBoolean homeQueued = new AtomicBoolean();
    private final HomePublish homePublish = new HomePublish();
    private long homeRevision;
    private volatile boolean closed;
    private Thread loop;

    public ShellClient(Path socket, String instance, String nonce, Settings settings) {
        this(socket, instance, nonce, settings, null, SETTING_TIMEOUT);
    }

    private ShellClient(Path socket, String instance, String nonce, Settings settings, String configProblem) {
        this(socket, instance, nonce, settings, configProblem, SETTING_TIMEOUT);
    }

    ShellClient(Path socket, String instance, String nonce, Settings settings, Duration settingTimeout) {
        this(socket, instance, nonce, settings, null, settingTimeout);
    }

    private ShellClient(Path socket, String instance, String nonce, Settings settings, String configProblem,
                        Duration settingTimeout) {
        this.socket = socket;
        this.instance = instance;
        this.nonce = nonce;
        this.settings = Objects.requireNonNull(settings);
        this.settingTimeout = settingTimeout;
        this.configProblem = configProblem;
        var random = new byte[4];
        new SecureRandom().nextBytes(random);
        // Request IDs must never repeat within a desktop instance's journal, even across game restarts.
        this.session = HexFormat.of().formatHex(random);
    }

    /**
     * True when the AresOS session started this game: its supervisor (package 23), or run-hub.sh, passed the desktop
     * instance, the launch nonce and a place for the helper's socket. Then the game's window is the desktop.
     */
    public static boolean configured(Map<String, String> environment) {
        return present(environment.get("ARESOS_DESKTOP_INSTANCE")) && present(environment.get("ARESOS_LAUNCH_NONCE"))
                && (present(environment.get("ARESOS_SHELL_SOCKET")) || present(environment.get("XDG_RUNTIME_DIR")));
    }

    private static boolean present(String value) { return value != null && !value.isBlank(); }

    /** The supervisor (package 23) passes the socket, desktop instance and launch nonce in the environment. */
    public static ShellClient fromEnvironment(Map<String, String> environment, Settings settings) {
        String runtime = environment.get("XDG_RUNTIME_DIR"), override = environment.get("ARESOS_SHELL_SOCKET");
        String instance = environment.get("ARESOS_DESKTOP_INSTANCE"), nonce = environment.get("ARESOS_LAUNCH_NONCE");
        Path path = override != null && !override.isBlank() ? Path.of(override)
                : runtime != null && !runtime.isBlank() ? Path.of(runtime, "aresos", "shell.sock") : null;
        String problem = null;
        if (instance == null || instance.isBlank() || nonce == null || nonce.isBlank())
            problem = "this game was not started by the AresOS session (no launch nonce)";
        else if (path == null) problem = "XDG_RUNTIME_DIR is not set";
        return new ShellClient(path, instance, nonce, settings, problem);
    }

    public void addListener(Listener listener) {
        synchronized (listeners) {
            listeners.add(Objects.requireNonNull(listener));
            // Replay under the dispatch lock so a newer event cannot arrive before this snapshot.
            if (!closed && lastFocus != null) tellFocus(listener, lastFocus);
        }
    }
    public Status status() { return status; }
    /** The last complete list; it is kept while the helper is away or its list will not hold still. */
    public List<App> apps() { return catalogue.apps(); }
    /** True when the last complete list said where each program came from (a 1.1 helper). */
    public boolean detailed() { return catalogue.detailed(); }

    static String protocol(int minor) { return "aresos-shell/" + MAJOR + "." + minor; }
    /** True when the helper confirms windows; otherwise a started process counts as opened, as on Windows. */
    public boolean tracksWindows() { return windows; }

    public synchronized void start() {
        if (loop != null || closed) return;
        if (configProblem != null) {
            setStatus(new Status(State.UNAVAILABLE, configProblem));
            firstAttempt.completeExceptionally(new ShellException("not_configured", configProblem));
            return;
        }
        loop = Thread.ofPlatform().daemon().name("aresos-shell").start(this::run);
        long period = settings.heartbeat().toMillis();
        timer.scheduleAtFixedRate(this::watch, period, period, TimeUnit.MILLISECONDS);
    }

    /** Waits for the first connection attempt; later reconnects refresh apps through {@link Listener#apps}. */
    public List<App> awaitApps(Duration timeout) throws IOException {
        return awaitCatalogue(timeout).apps();
    }

    /** Startup may wait for readiness, but must not reapply this older snapshot after later callbacks. */
    public AppList awaitCatalogue(Duration timeout) throws IOException {
        try {
            return firstAttempt.get(timeout.toMillis(), TimeUnit.MILLISECONDS);
        } catch (ExecutionException error) {
            if (error.getCause() instanceof IOException io) throw io;
            throw new IOException(error.getCause());
        } catch (TimeoutException error) {
            throw new ShellException("helper_unavailable", "no answer from the app helper");
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            throw new IOException(error);
        }
    }

    /** One deliberate action, one request ID. A reconnect resends it under the same ID, so it never launches twice. */
    public CompletableFuture<Launch> open(String appId) {
        return open(appId, null);
    }

    /**
     * Like {@link #open(String)}, and says on which screen the app should open: {@link #SCREEN_WORLD} for the search
     * over the world (package 53d), whose app opens where the world is even when the pointer is on the other screen.
     * Null leaves the place to the helper. The hint is part of 1.2: a helper that agreed to less never sees it.
     */
    public CompletableFuture<Launch> open(String appId, String screen) {
        return open(appId, screen, false);
    }

    /** Focus an open window or start the app, using the same open request on older helpers. */
    public CompletableFuture<Launch> activate(String appId, String screen) {
        return open(appId, screen, true);
    }

    public boolean canActivateApps() {
        var current = connection;
        return !closed && current != null && current.activateApp;
    }

    public Map<String, AppWindows> appWindows() {
        var current = connection;
        return closed || current == null ? Map.of() : current.appWindows;
    }

    /** A frame takes its windows and colour from the same helper connection. */
    public OpenAppsSnapshot openAppsSnapshot() {
        synchronized (settingLock) {
            var current = connection;
            return closed || current == null ? OpenAppsSnapshot.EMPTY
                    : new OpenAppsSnapshot(current.appWindows, current.openAppsColour);
        }
    }

    public SettingView settingView() {
        synchronized (settingLock) {
            var current = connection;
            if (!offersSettings(current))
                return new SettingView(false, false, false, OpenAppsColour.WHITE, homeSaving, homeMessage);
            return new SettingView(true, canPickPicture(current), canCycleOpenAppsColour(current),
                    current.openAppsColour, homeSaving, homeMessage);
        }
    }

    private boolean offersSettings(Connection current) {
        return !closed && current != null && current.offersSettings;
    }

    private boolean canPickPicture(Connection current) {
        return current.settingPick == null && !homeSaved && "minecraft".equals(current.homeStyle);
    }

    private static boolean canCycleOpenAppsColour(Connection current) {
        return current.settingPick == null && current.knowsOpenAppsColour;
    }

    public boolean pickPicture() { return pickSetting(true); }

    public void cycleOpenAppsColour() { pickSetting(false); }

    private boolean pickSetting(boolean picture) {
        synchronized (settingLock) {
            var current = connection;
            if (!offersSettings(current) || !(picture ? canPickPicture(current) : canCycleOpenAppsColour(current)))
                return false;
            var message = request("s", "set_setting");
            String name = picture ? "home" : "open-apps";
            var colour = picture ? null : current.openAppsColour.next();
            message.addProperty("name", name);
            message.addProperty("value", picture ? "picture" : colour.value);
            var pick = new SettingPick(text(message, "id"), name, colour);
            current.settingPick = pick;
            if (picture) {
                homeMessage = null;
                homeSaving = true;
            }
            try {
                pick.deadline = timer.schedule(() -> expireSetting(current, pick), settingTimeout.toNanos(),
                        TimeUnit.NANOSECONDS);
                if (later(() -> sendSetting(current, pick, message))) return true;
            } catch (RejectedExecutionException stopped) {
                // close() may shut down the executors before the connection loop exits.
            }
            finishSetting(current, pick, false, null);
            return false;
        }
    }

    private void sendSetting(Connection current, SettingPick pick, JsonObject message) {
        synchronized (settingLock) {
            if (connection != current || current.settingPick != pick || closed) return;
        }
        try { current.send(message); }
        catch (IOException lost) { current.close(); }
    }

    private void expireSetting(Connection current, SettingPick pick) {
        synchronized (settingLock) {
            if (current.settingPick == pick) finishSetting(current, pick, false, null);
        }
    }

    private void reportSettings(Connection current, JsonObject message) {
        if (!current.offersSettings) return;
        synchronized (settingLock) {
            current.homeStyle = text(message, "home");
            var colour = OpenAppsColour.reported(text(message, "open-apps"));
            current.knowsOpenAppsColour = colour != null;
            if (colour != null) current.openAppsColour = colour;
            var pick = current.settingPick;
            if (pick != null && pick.answered && pick.colour == colour) finishSetting(current, pick, false, null);
        }
    }

    private void settingReply(Connection current, String id, JsonObject message) {
        synchronized (settingLock) {
            var pick = current.settingPick;
            if (pick == null || !pick.id.equals(id) || pick.accepted || !message.has("ok")) return;
            if (bool(message, "ok") && "accepted".equals(text(message, "state"))) pick.accepted = true;
            else finishSetting(current, pick, false, line(message, "message", 200));
        }
    }

    private void settingResult(Connection current, JsonObject message) {
        synchronized (settingLock) {
            var pick = current.settingPick;
            if (pick == null || !pick.accepted || pick.answered || !pick.id.equals(text(message, "request_id"))
                    || !pick.name.equals(text(message, "name"))) return;
            String result = text(message, "result");
            boolean saved = "saved".equals(result);
            boolean pending = "pending".equals(result);
            boolean accepted = saved || pending;
            boolean known = accepted || "unchanged".equals(result) || message.get("result") == JsonNull.INSTANCE;
            if (!pick.home() && accepted && (!current.knowsOpenAppsColour || current.openAppsColour != pick.colour)) {
                // A write result is not the colour snapshot. Keep the next click from repeating a stale colour.
                pick.answered = true;
                return;
            }
            String answer = known ? line(message, "text", SETTING_RESULT_CHARS * 2) : null;
            if (answer != null && answer.codePointCount(0, answer.length()) > SETTING_RESULT_CHARS) answer = null;
            // After pending the slot is free again: the helper sends no new settings event when a stop is called off,
            // so an explicit retry may not wait for one. The supervisor answers it (pending again, or a fresh stop).
            finishSetting(current, pick, saved, answer);
        }
    }

    /** Called with settingLock held. Only the matching request can release its slot. */
    private void finishSetting(Connection current, SettingPick pick, boolean saved, String message) {
        current.settingPick = null;
        if (pick.deadline != null) pick.deadline.cancel(false);
        if (pick.home()) {
            homeSaving = false;
            homeSaved = saved;
            homeMessage = message == null ? UNCONFIRMED : message;
        }
    }

    public boolean canPickWorld() { return world != null && canPickWorld(connection); }

    private boolean canPickWorld(Connection current) {
        return !closed && current != null && current.worldPicked
                && opens.values().stream().noneMatch(open -> !open.future().isDone())
                && current.appWindows.values().stream().anyMatch(app -> !app.hidden());
    }

    /** A world click is transient. A later connection or world must never replay it. */
    public void worldPicked() {
        var current = connection;
        String pickedWorld = world;
        if (pickedWorld == null || !canPickWorld(current)) return;
        later(() -> {
            if (connection != current || !pickedWorld.equals(world) || !pickedWorld.equals(current.reportedWorld)) return;
            try { current.send(request("wp", "world_picked")); }
            catch (IOException lost) { current.close(); }
        });
    }

    private CompletableFuture<Launch> open(String appId, String screen, boolean bringBack) {
        if (screen != null && !SCREEN_WORLD.equals(screen)) throw new IllegalArgumentException("unknown screen: " + screen);
        var future = new CompletableFuture<Launch>();
        if (connection == null) {
            future.completeExceptionally(notConnected());
            return future;
        }
        var open = new PendingOpen("o-" + session + "-" + ids.incrementAndGet(), appId, screen, bringBack, future);
        opens.put(open.id(), open);
        // One deadline, two meanings (package 40): a helper that never answered, or one that started the program and
        // is still waiting for a window it can tell is this program's. The second is said as what it is.
        try {
            var deadline = timer.schedule(() -> { future.completeExceptionally(open.starting
                    ? new ShellException("no_window", "it started, but no window of it appeared")
                    : new TimeoutException()); }, settings.openTimeout().toMillis(), TimeUnit.MILLISECONDS);
            future.whenComplete((result, error) -> {
                opens.remove(open.id());
                deadline.cancel(false);
            });
        } catch (RejectedExecutionException closedAlready) {
            opens.remove(open.id());
            future.completeExceptionally(notConnected());
            return future;
        }
        // Writes never run on the render thread: a stalled helper must not freeze the game.
        boolean queued = later(() -> {
            var current = connection;
            if (current == null || future.isDone()) return;
            sendOnce(current, open);
        });
        if (!queued) future.completeExceptionally(notConnected());
        return future;
    }

    /** The desktop world is loaded with usable input (its save folder name), or null when it is not. */
    public void world(String id) {
        if (Objects.equals(id, world)) return;
        world = id;
        later(() -> {
            var current = connection;
            if (current != null) sendWorld(current);
        });
    }

    /** Once a helper has offered home_state, keep capturing changes during a disconnect for its next hello. */
    public boolean tracksHome() { return homeSupported; }

    /** Called by the server with a complete snapshot, or null when the home closes. */
    public void home(HomeState snapshot) {
        home = snapshot;
        if (snapshot != null && connection != null) queueHome();
    }

    private void queueHome() {
        if (homeQueued.compareAndSet(false, true) && !later(() -> {
            homeQueued.set(false);
            sendHome();
        })) homeQueued.set(false);
    }

    /** Package-private for the tests, which hold the writer to put its tasks in a chosen order. */
    boolean later(Runnable task) {
        try {
            writer.execute(task);
            return true;
        } catch (RejectedExecutionException closedAlready) {
            return false;
        }
    }

    @Override public void close() {
        closed = true;
        setStatus(new Status(State.CLOSED, "closed"));
        for (var current : new Connection[] {connection, attempt}) if (current != null) current.close();
        if (loop != null) loop.interrupt();
        timer.shutdownNow();
        writer.shutdownNow();
        var error = new ShellException("closed", "app helper connection closed");
        opens.values().forEach(open -> open.future().completeExceptionally(error));
        firstAttempt.completeExceptionally(error);
    }

    /** A short reason for the action bar, such as "not installed" or "app helper unavailable". */
    public static String describe(Throwable error) {
        var cause = error;
        while ((cause instanceof CompletionException || cause instanceof ExecutionException) && cause.getCause() != null)
            cause = cause.getCause();
        if (cause instanceof TimeoutException) return "no answer from the app helper";
        if (cause instanceof ShellException shell) return shell.getMessage();
        return "app helper unavailable";
    }

    static String reason(String code, String detail) {
        if (code == null) return "app helper error";
        return switch (code) {
            case "unknown_app" -> "not an app on AresOS";
            case "unavailable" -> "not_installed".equals(detail) ? "not installed"
                    : "unavailable" + (detail == null ? "" : " (" + clip(detail) + ")");
            case "launch_failed" -> "it failed to start";
            case "no_window" -> "no window appeared";
            case "activation_refused", "activation_timeout" -> "its window could not be brought back";
            case "launch_uncertain" -> "the app helper restarted while opening it";
            case "journal_full" -> "too many launches just now, try again shortly";
            case "incompatible_version", "not_authorized" -> "app helper incompatible";
            default -> "app helper error (" + clip(code) + ")";
        };
    }

    private static String clip(String text) {
        var clean = text.replaceAll("[^\\x20-\\x7e]", "?");
        return clean.length() <= 48 ? clean : clean.substring(0, 48);
    }

    private ShellException notConnected() {
        var current = status;
        return current.state() == State.INCOMPATIBLE
                ? new ShellException("incompatible_version", "app helper incompatible")
                : new ShellException("helper_unavailable", "app helper unavailable");
    }

    private void setStatus(Status next) {
        var previous = status;
        status = next;
        if (previous.state() != next.state() || !previous.detail().equals(next.detail())) {
            LOG.log(next.state() == State.CONNECTED ? System.Logger.Level.INFO : System.Logger.Level.WARNING,
                    "AresOS app helper: " + next.state() + " (" + next.detail() + ")");
            for (var listener : listeners) {
                try { listener.status(next); }
                catch (RuntimeException error) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", error); }
            }
        }
    }

    // ------------------------------------------------------------ connection loop

    private void run() {
        long retry = settings.firstRetry().toMillis();
        while (!closed) {
            Status failure;
            ShellException first;
            try {
                setStatus(new Status(State.STARTING, "connecting to the app helper"));
                session();
                retry = settings.firstRetry().toMillis();
                failure = new Status(State.UNAVAILABLE, "lost the connection to the app helper");
                first = null;
            } catch (ShellException refused) {
                failure = new Status(State.INCOMPATIBLE, refused.getMessage());
                first = refused;
            } catch (IOException | RuntimeException error) {
                failure = new Status(State.UNAVAILABLE, error.getMessage() == null ? error.toString() : error.getMessage());
                first = new ShellException("helper_unavailable", "app helper unavailable: " + failure.detail());
            }
            if (closed) return;
            setStatus(failure);
            // Status first: whoever waits on the first attempt must see why it failed.
            if (first != null) firstAttempt.completeExceptionally(first);
            // An incompatible helper only changes with an image update, so retry it slowly.
            long wait = failure.state() == State.INCOMPATIBLE ? Math.max(30_000, settings.maxRetry().toMillis()) : retry;
            retry = Math.min(retry * 2, settings.maxRetry().toMillis());
            try { Thread.sleep(wait); }
            catch (InterruptedException interrupted) { return; }
        }
    }

    private void session() throws IOException {
        var current = new Connection(SocketChannel.open(StandardProtocolFamily.UNIX));
        attempt = current;
        try {
            current.channel.connect(UnixDomainSocketAddress.of(socket));
            var hello = request("h", "hello");
            hello.addProperty("major", MAJOR);
            hello.addProperty("minor", MINOR);
            hello.add("capabilities", JSON.toJsonTree(CAPABILITIES));
            hello.add("requires", JSON.toJsonTree(REQUIRES));
            hello.addProperty("instance", instance);
            hello.addProperty("nonce", nonce);
            var reply = timedCall(current, hello);
            if (!bool(reply, "ok")) {
                String code = text(reply, "error");
                String detail = "the app helper refused this desktop (" + clip(String.valueOf(code)) + ")";
                // The supervisor can hand over the launch after the first hello.
                if ("not_ready".equals(code)) throw new IOException(detail);
                throw new ShellException(code, detail);
            }
            var offered = new HashSet<String>();
            if (reply.get("capabilities") instanceof JsonArray array)
                for (var value : array) if (value.isJsonPrimitive()) offered.add(value.getAsString());
            if (number(reply, "major") != MAJOR || !offered.containsAll(REQUIRES))
                throw new ShellException("incompatible_version", "the app helper lacks " + protocol(0) + " list/open");
            // The reply names the lower minor of the two sides. A helper that claims more than ours is held to ours.
            current.minor = Math.clamp(number(reply, "minor"), 0, MINOR);
            current.homeState = current.minor >= 2 && offered.contains("home_state");
            current.activateApp = current.minor >= 3 && offered.contains("activate_app");
            current.appsState = current.minor >= 3 && offered.contains("apps_state");
            current.worldPicked = current.minor >= 3 && offered.contains("world_picked");
            current.offersSettings = current.minor >= 3 && offered.contains("settings");
            windows = offered.contains("windows") && offered.contains("app_state");
            var listed = firstList(current);
            var snapshot = listed == null ? null : keep(current, listed);
            connection = current;
            setStatus(new Status(State.CONNECTED, windows ? "tracking windows" : "without window tracking"));
            if (snapshot != null) announce(snapshot);
            // Without a complete list nothing is known yet; whoever waits must not take an empty list for one.
            else firstAttempt.completeExceptionally(new ShellException("list_incomplete",
                    "the app helper's app list did not hold still"));
            if (current.homeState) {
                homeSupported = true;
                queueHome();
            }
            synchronized (current) { current.listing = false; }
            scheduleRefresh(current);
            // Requests the old connection may have carried: the helper answers a known ID without launching again.
            // The writer sends them, so this thread starts reading at once and can never block both directions.
            for (var open : opens.values()) later(() -> {
                if (open.future().isDone()) return;
                sendOnce(current, open);
            });
            // Watched launches too: a failure the helper recorded while we were away comes back as their answer.
            for (var open : watching.values()) later(() -> {
                if (!watching.containsKey(open.id())) return;
                sendOnce(current, open);
            });
            later(() -> sendWorld(current));
            try {
                while (!closed) dispatch(current, current.read());
            } catch (IOException lost) {
                if (!closed) LOG.log(System.Logger.Level.WARNING, "AresOS app helper connection lost: " + lost.getMessage());
            }
        } catch (IOException error) {
            if (current.expired) throw new IOException("no answer from the app helper");
            throw error;
        } finally {
            synchronized (settingLock) {
                if (connection == current) connection = null;
                var pick = current.settingPick;
                if (pick != null) finishSetting(current, pick, false, null);
            }
            if (attempt == current) attempt = null;
            current.close();
            synchronized (listeners) { lastFocus = null; }
            // A helper that is gone must never leave the world paused.
            setCovered(false);
        }
    }

    /** The protocol field is a placeholder here: {@link Connection#send} writes the connection's own version. */
    private JsonObject request(String prefix, String operation) {
        var message = new JsonObject();
        message.addProperty("protocol", PROTOCOL);
        message.addProperty("id", prefix + "-" + session + "-" + ids.incrementAndGet());
        message.addProperty("op", operation);
        return message;
    }

    private JsonObject openRequest(Connection current, PendingOpen open) {
        var message = new JsonObject();
        message.addProperty("protocol", PROTOCOL);
        message.addProperty("id", open.id());
        message.addProperty("op", open.bringBack && current.activateApp ? "activate_app" : "open_app");
        message.addProperty("app_id", open.appId());
        // An older helper calls the key malformed and would open nothing; without it the app opens where the pointer is.
        if (open.screen != null && current.minor >= 2) message.addProperty("screen", open.screen);
        return message;
    }

    /** Writer only. A failed/partial write waits for a new connection before it can be replayed. */
    private void sendOnce(Connection current, PendingOpen open) {
        if (connection != current || open.lastSent == current) return;
        open.lastSent = current;
        try { current.send(openRequest(current, open)); }
        catch (IOException lost) { current.close(); }
    }

    /** Sends a request and reads until its reply; anything else that arrives meanwhile is dispatched normally. */
    private JsonObject call(Connection current, JsonObject message) throws IOException {
        String id = text(message, "id");
        current.send(message);
        while (true) {
            var reply = current.read();
            if (id.equals(text(reply, "id")) && reply.has("ok") && !reply.has("event")) return reply;
            dispatch(current, reply);
        }
    }

    /** {@link #call} with the reply timeout: a helper that stops answering drops the connection. */
    private JsonObject timedCall(Connection current, JsonObject message) throws IOException {
        var watchdog = timer.schedule(current::expire, settings.replyTimeout().toMillis(), TimeUnit.MILLISECONDS);
        try { return call(current, message); }
        finally { watchdog.cancel(false); }
    }

    // ------------------------------------------------------------ the app list

    private JsonObject listRequest(Listing listing) {
        var message = request("l", "list_apps");
        if (listing.cursor() != null) message.addProperty("cursor", listing.cursor());
        return message;
    }

    /** The session's first list, page by page. Null when it did not hold still: the list from before is kept. */
    private List<App> firstList(Connection current) throws IOException {
        var listing = new Listing(current.minor >= 1);
        synchronized (current) { current.listStarted = System.nanoTime(); }
        while (true) {
            switch (listing.accept(timedCall(current, listRequest(listing)))) {
                case DONE -> { return listing.apps(); }
                case GIVE_UP -> {
                    LOG.log(System.Logger.Level.WARNING, "AresOS app helper: " + listing.problem() + "; app list kept as it was");
                    return null;
                }
                case NEXT -> { }
            }
        }
    }

    private AppList keep(Connection current, List<App> listed) {
        var snapshot = new AppList(listed, current.minor >= 1);
        catalogue = snapshot;
        return snapshot;
    }

    private void announce(AppList listed) {
        for (var listener : listeners) {
            try { listener.catalogue(listed); }
            catch (RuntimeException error) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", error); }
        }
        firstAttempt.complete(listed);
    }

    /** The helper said its list or a picture changed. Only a helper that agreed to 1.1 may say so. */
    private void appsChanged(Connection current) {
        if (current.minor < 1) return;
        synchronized (current) { current.changed = true; }
        scheduleRefresh(current);
    }

    /**
     * Lists again if a change is waiting, no list is running and none is planned, and no sooner than the interval
     * after the last list began. Changes that arrive meanwhile share that one list.
     */
    private void scheduleRefresh(Connection current) {
        long wait;
        synchronized (current) {
            if (!current.changed || current.listing || current.scheduled) return;
            current.scheduled = true;
            wait = settings.relistInterval().toNanos() - (System.nanoTime() - current.listStarted);
        }
        try { timer.schedule(() -> startRefresh(current), Math.max(0, wait), TimeUnit.NANOSECONDS); }
        catch (RejectedExecutionException closedAlready) { }
    }

    private void startRefresh(Connection current) {
        synchronized (current) {
            current.scheduled = false;
            current.changed = false;
            current.listing = true;
            current.listStarted = System.nanoTime();
            current.refresh = new Listing(true);
        }
        requestPage(current);
    }

    /** Asks for the refresh's next page. The reply comes back through {@link #dispatch}; the watchdog never writes. */
    private void requestPage(Connection current) {
        var message = listRequest(current.refresh);
        String id = text(message, "id");
        synchronized (current) { current.refreshId = id; }
        try {
            // A page that never comes must not block every later refresh.
            timer.schedule(() -> { if (claim(current, id)) endRefresh(current, null, "a page of the app list never came"); },
                    settings.replyTimeout().toMillis(), TimeUnit.MILLISECONDS);
        } catch (RejectedExecutionException closedAlready) {
            return;
        }
        later(() -> {
            try { current.send(message); }
            catch (IOException lost) { current.close(); }
        });
    }

    /** True for exactly one caller per page request: its reply, or its timeout. */
    private static boolean claim(Connection current, String id) {
        synchronized (current) {
            if (!id.equals(current.refreshId)) return false;
            current.refreshId = null;
            return true;
        }
    }

    private void refreshPage(Connection current, JsonObject reply) {
        var listing = current.refresh;
        Listing.Step step;
        try { step = listing.accept(reply); }
        catch (ShellException refused) {
            endRefresh(current, null, refused.getMessage());
            return;
        }
        switch (step) {
            case NEXT -> requestPage(current);
            case DONE -> endRefresh(current, listing.apps(), null);
            case GIVE_UP -> endRefresh(current, null, listing.problem());
        }
    }

    private void endRefresh(Connection current, List<App> listed, String problem) {
        synchronized (current) {
            current.listing = false;
            current.refresh = null;
        }
        if (listed == null) LOG.log(System.Logger.Level.WARNING, "AresOS app helper: " + problem + "; app list kept as it was");
        else if (connection == current) {
            announce(keep(current, listed));
        }
        scheduleRefresh(current);
    }

    /** Runs on the writer only, so reports on one connection never race; each change is reported once. */
    private void sendWorld(Connection current) {
        String id = world;
        if (Objects.equals(id, current.reportedWorld)) return;
        try {
            if (id == null) current.send(heartbeatMessage(null));
            else {
                var message = request("w", "world_ready");
                message.addProperty("instance", instance);
                message.addProperty("nonce", nonce);
                message.add("world", worldObject(id));
                current.send(message);
            }
            current.reportedWorld = id;
        } catch (IOException lost) { current.close(); }
    }

    /** The writer owns one transfer per connection. A newer snapshot waits for the final acknowledgement. */
    private void sendHome() {
        var current = connection;
        var latest = home;
        if (current == null || !current.homeState || current.homeTransfer != null || latest == null
                || latest.equals(current.lastHome)) return;
        long now = System.nanoTime();
        long wait = current.lastHome == null ? 0 : TimeUnit.SECONDS.toNanos(1) - (now - current.homeStarted);
        if (wait > 0) {
            if (!current.homeScheduled) {
                current.homeScheduled = true;
                afterHome(wait, () -> {
                    current.homeScheduled = false;
                    sendHome();
                });
            }
            return;
        }
        var parts = homePublish.messages(latest, Long.toUnsignedString(++homeRevision),
                () -> request("p", "publish_home"), MAX_MESSAGE);
        current.lastHome = latest;
        current.homeStarted = System.nanoTime();
        current.homeTransfer = new HomeTransfer(parts.iterator());
        sendHomePart(current);
    }

    private void sendHomePart(Connection current) {
        var transfer = current.homeTransfer;
        var message = transfer.parts.next();
        String id = text(message, "id");
        transfer.id = id;
        try {
            current.send(message);
            transfer.deadline = afterHome(settings.replyTimeout().toNanos(), () -> {
                if (connection == current && current.homeTransfer == transfer && id.equals(transfer.id)) {
                    LOG.log(System.Logger.Level.WARNING, "AresOS app helper did not acknowledge a home part; reconnecting");
                    current.close();
                }
            });
        } catch (IOException lost) { current.close(); }
    }

    private ScheduledFuture<?> afterHome(long nanos, Runnable task) {
        try { return timer.schedule(() -> later(task), nanos, TimeUnit.NANOSECONDS); }
        catch (RejectedExecutionException closedAlready) { return null; }
    }

    private void homeReply(Connection current, String id, JsonObject reply) {
        var transfer = current.homeTransfer;
        if (current != connection || transfer == null || !id.equals(transfer.id)) return;
        if (transfer.deadline != null) transfer.deadline.cancel(false);
        if (bool(reply, "ok") && transfer.parts.hasNext()) {
            sendHomePart(current);
            return;
        }
        if (!bool(reply, "ok")) {
            String detail = text(reply, "message");
            LOG.log(System.Logger.Level.WARNING, "AresOS app helper refused publish_home ("
                    + clip(String.valueOf(text(reply, "error"))) + "): " + (detail == null ? "no reason given" : clip(detail)));
        }
        current.homeTransfer = null;
        sendHome();
    }

    private static final class HomeTransfer {
        final Iterator<JsonObject> parts;
        String id;
        ScheduledFuture<?> deadline;

        HomeTransfer(Iterator<JsonObject> parts) { this.parts = parts; }
    }

    /** The watchdog. It never writes, so a write blocked on a helper that stopped reading cannot stop it. */
    private void watch() {
        try {
            long now = System.nanoTime();
            for (var current : new Connection[] {connection, attempt}) {
                if (current != null && current.writing && now - current.writeStarted > settings.replyTimeout().toNanos()) {
                    LOG.log(System.Logger.Level.WARNING, "AresOS app helper stopped reading; reconnecting");
                    current.close();
                }
            }
            var current = connection;
            if (current == null) return;
            // A helper that stops answering (even heartbeats) is treated like one that went away.
            if (now - current.lastReceived > settings.heartbeat().toNanos() * 3 + settings.replyTimeout().toNanos()) {
                LOG.log(System.Logger.Level.WARNING, "AresOS app helper stopped answering; reconnecting");
                current.close();
                return;
            }
            later(() -> heartbeat(current));
        } catch (RuntimeException error) {
            LOG.log(System.Logger.Level.ERROR, "AresOS app helper watchdog failed", error);
        }
    }

    /**
     * The periodic heartbeat, on the writer. A not-ready heartbeat takes the world back on the helper's side (Super is
     * off until a fresh world_ready), so it counts as reporting "no world": when the same save is ready again,
     * {@link #sendWorld} reports it again instead of taking it as already told (review 1, should-fix 3).
     */
    private void heartbeat(Connection current) {
        String id = world;
        try {
            current.send(heartbeatMessage(id));
            if (id == null) current.reportedWorld = null;
        } catch (IOException | RuntimeException lost) { current.close(); }
    }

    /** Package-private for the tests: the watchdog's heartbeat on the current connection, run where it is called. */
    void heartbeatNow() {
        var current = connection;
        if (current != null) heartbeat(current);
    }

    /** Ready with the world {@code id}, or not ready when it is null. */
    private JsonObject heartbeatMessage(String id) {
        var message = request("b", "heartbeat");
        message.addProperty("instance", instance);
        message.addProperty("nonce", nonce);
        message.addProperty("ready", id != null);
        if (id != null) message.add("world", worldObject(id));
        return message;
    }

    /** The desktop world's identity, as world_ready, heartbeats and the lifecycle channel's world_saved name it. */
    static JsonObject worldObject(String id) {
        var object = new JsonObject();
        object.addProperty("id", id);
        object.addProperty("desktop", true);
        return object;
    }

    private void dispatch(Connection current, JsonObject message) {
        if (message.has("event")) {
            switch (String.valueOf(text(message, "event"))) {
                case "apps_changed" -> appsChanged(current);
                case "apps_state" -> {
                    if (current.appsState) current.appWindows = parseAppsState(message);
                }
                case "settings" -> reportSettings(current, message);
                case "setting_result" -> settingResult(current, message);
                case "app_state" -> {
                    String id = String.valueOf(text(message, "request_id"));
                    var open = opens.get(id);
                    if (open != null) update(open, message);
                    else if (watching.containsKey(id)) lateUpdate(id, message);
                }
                case "shell_covered" -> setCovered(bool(message, "covered"));
                // A 1.2 event: an older connection never offered it, and never acts on one that comes anyway.
                case "shell_search" -> {
                    if (current.minor < 2) return;
                    for (var listener : listeners) {
                        try { listener.search(); }
                        catch (RuntimeException error) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", error); }
                    }
                }
                case "shell_focus" -> {
                    var focus = new Focus("foreground".equals(text(message, "focus")), text(message, "reason"),
                            text(message, "app_id"), bool(message, "activated"));
                    synchronized (listeners) {
                        lastFocus = focus;
                        for (var listener : listeners) tellFocus(listener, focus);
                    }
                }
                default -> { }
            }
            return;
        }
        String id = String.valueOf(text(message, "id"));
        if (id.startsWith("s-")) {
            settingReply(current, id, message);
            return;
        }
        if (id.startsWith("p-")) {
            later(() -> homeReply(current, id, message));
            return;
        }
        if (claim(current, id)) {
            refreshPage(current, message);
            return;
        }
        var open = opens.get(id);
        if (open != null) update(open, message);
        else if (watching.containsKey(id)) lateUpdate(id, message);
    }

    static Map<String, AppWindows> parseAppsState(JsonObject message) {
        var snapshot = new HashMap<String, AppWindows>();
        if (message.get("apps") instanceof JsonArray apps) {
            for (var value : apps) {
                if (!(value instanceof JsonObject app)) continue;
                String id = text(app, "id");
                int count = number(app, "windows");
                if (id != null && count > 0) snapshot.put(id, new AppWindows(count, bool(app, "active"), bool(app, "hidden")));
            }
        }
        return Map.copyOf(snapshot);
    }

    private void setCovered(boolean now) {
        if (covered == now) return;
        covered = now;
        for (var listener : listeners) {
            try { listener.covered(now); }
            catch (RuntimeException error) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", error); }
        }
    }

    private static void tellFocus(Listener listener, Focus focus) {
        try { listener.focus(focus); }
        catch (RuntimeException error) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", error); }
    }

    private void update(PendingOpen open, JsonObject message) {
        String state = text(message, "state"), error = text(message, "error");
        if (state == null || "failed".equals(state)) {
            open.future().completeExceptionally(new ShellException(String.valueOf(error), reason(error, text(message, "reason"))));
            return;
        }
        boolean opened = switch (state) {
            case "focused", "background", "closed", "activated" -> true;
            case "starting" -> !windows;
            default -> false;
        };
        if (!opened) {
            if ("starting".equals(state)) open.starting = true;
            return;
        }
        if ("starting".equals(state)) {
            // Counted as opened without a window to confirm it; a failure may still follow (systemd-run failing).
            watching.put(open.id(), open);
            try { timer.schedule(() -> watching.remove(open.id()), settings.openTimeout().toMillis(), TimeUnit.MILLISECONDS); }
            catch (RejectedExecutionException closedAlready) { watching.remove(open.id()); }
        }
        open.future().complete(new Launch(open.id(), text(message, "launch_id"), state));
    }

    private void lateUpdate(String id, JsonObject message) {
        String state = text(message, "state");
        if (!"failed".equals(state) && !"closed".equals(state)) return;
        var open = watching.remove(id);
        if (open == null || !"failed".equals(state)) return;
        String error = text(message, "error");
        var failure = new ShellException(String.valueOf(error), reason(error, text(message, "reason")));
        for (var listener : listeners) {
            try { listener.launchFailed(open.appId(), open.id(), failure); }
            catch (RuntimeException problem) { LOG.log(System.Logger.Level.ERROR, "Shell listener failed", problem); }
        }
    }

    /** One list_apps in progress, fed page by page: the session's first list and every later refresh. */
    private static final class Listing {
        enum Step { NEXT, DONE, GIVE_UP }

        private final boolean details;
        private final List<App> rows = new ArrayList<>();
        private final Set<String> seen = new HashSet<>();
        private String revision, cursor, problem;
        private int pages, restarts;

        /** @param details the helper agreed to 1.1: follow {@code next} and read what the system knows */
        Listing(boolean details) { this.details = details; }

        /** The cursor of the page to ask for; null asks for the first page. */
        String cursor() { return cursor; }
        String problem() { return problem; }
        List<App> apps() { return List.copyOf(rows); }

        /** Takes one reply. NEXT: ask for {@link #cursor}. DONE: {@link #apps} is the complete list. */
        Step accept(JsonObject reply) throws ShellException {
            if (!bool(reply, "ok") || !(reply.get("apps") instanceof JsonArray page))
                throw new ShellException(String.valueOf(text(reply, "error")), "the app helper could not list apps");
            String now = text(reply, "revision");
            if (details && (now == null || now.isEmpty())) return giveUp("it sent no valid app-list revision");
            if (pages == 0) revision = now;
            else if (!Objects.equals(revision, now)) {
                // The list changed between two pages, so what was collected mixes two lists. Start over.
                if (restarts++ == LIST_RESTARTS) return giveUp("its app list changed during every try");
                rows.clear();
                seen.clear();
                pages = 0;
                cursor = null;
                return Step.NEXT;
            }
            pages++;
            for (var row : page) {
                // Same rules as apps.json; a bad row is skipped rather than breaking the whole catalogue.
                var app = row instanceof JsonObject object ? entry(object, details) : null;
                if (app == null || !seen.add(app.id())) continue;
                if (rows.size() == MAX_APPS) return giveUp("its app list has more than " + MAX_APPS + " programs");
                rows.add(app);
            }
            var next = details ? reply.get("next") : null;
            if (next == null || next.isJsonNull()) return Step.DONE;
            String value = text(reply, "next");
            if (value == null || value.isEmpty() || value.length() > 64) return giveUp("it sent a cursor that is not one");
            if (pages == MAX_PAGES) return giveUp("its app list does not end");
            cursor = value;
            return Step.NEXT;
        }

        private Step giveUp(String why) {
            problem = why;
            return Step.GIVE_UP;
        }
    }

    private static App entry(JsonObject app, boolean details) {
        String id = text(app, "id"), name = text(app, "name");
        if (id == null || !id.matches("[a-z0-9_-]{1,64}") || name == null || name.isBlank()) return null;
        return new App(id, name.length() > 64 ? name.substring(0, 64) : name, bool(app, "available"),
                text(app, "reason"), details ? system(app) : null);
    }

    /**
     * The optional fields of a 1.1 entry (HUB.md 3.8). A field that is missing or breaks its rule is "not known";
     * in a list, a bad word is skipped and words past the sixteenth are ignored. Nothing here is ever run or opened
     * except the icon, which the icon pack reads under its own limits.
     */
    private static SystemInfo system(JsonObject app) {
        String source = text(app, "source"), icon = line(app, "icon", 4096), exec = line(app, "exec_name", 128);
        var terminal = app.get("terminal");
        return new SystemInfo(source != null && SystemInfo.SOURCES.contains(source) ? source : null,
                icon != null && icon.startsWith("/") ? icon : null,
                words(app.get("categories"), "[A-Za-z0-9-]{1,32}"), line(app, "generic_name", 64),
                words(app.get("keywords"), "[^\\p{Cntrl}]{1,32}"), line(app, "desktop_id", 128),
                exec != null && exec.indexOf('/') < 0 ? exec : null,
                terminal instanceof JsonPrimitive flag && flag.isBoolean() ? flag.getAsBoolean() : null);
    }

    /** A text of at most {@code limit} characters on one line, or null. */
    private static String line(JsonObject object, String key, int limit) {
        String value = text(object, key);
        return value == null || value.isBlank() || value.length() > limit
                || value.chars().anyMatch(Character::isISOControl) ? null : value;
    }

    private static List<String> words(JsonElement value, String rule) {
        if (!(value instanceof JsonArray array)) return null;
        var result = new ArrayList<String>();
        for (var element : array) {
            if (result.size() == 16) break;
            if (element instanceof JsonPrimitive word && word.isString() && word.getAsString().matches(rule)
                    && !word.getAsString().isBlank())
                result.add(word.getAsString());
        }
        return List.copyOf(result);
    }

    private static String text(JsonObject object, String key) {
        var value = object.get(key);
        return value instanceof JsonPrimitive primitive && primitive.isString() ? primitive.getAsString() : null;
    }

    private static boolean bool(JsonObject object, String key) {
        var value = object.get(key);
        return value instanceof JsonPrimitive primitive && primitive.isBoolean() && primitive.getAsBoolean();
    }

    private static int number(JsonObject object, String key) {
        var value = object.get(key);
        return value instanceof JsonPrimitive primitive && primitive.isNumber() ? primitive.getAsInt() : -1;
    }

    static byte[] wireBytes(JsonObject message) {
        return (JSON.toJson(message) + "\n").getBytes(StandardCharsets.UTF_8);
    }

    /** One socket connection: line framing, the size limit and a write lock. */
    private static final class Connection {
        final SocketChannel channel;
        private final ByteBuffer input = ByteBuffer.allocate(8192).flip();
        private final Object writeLock = new Object();
        private byte[] line = new byte[1024];
        private int length;
        volatile long lastReceived = System.nanoTime();
        volatile boolean writing;
        volatile long writeStarted;
        volatile String reportedWorld;
        volatile boolean expired;
        /** Our own minor until the helper's hello reply, then the one both sides speak. */
        volatile int minor = MINOR;
        boolean homeState;
        boolean activateApp, appsState, worldPicked;
        volatile Map<String, AppWindows> appWindows = Map.of();
        boolean offersSettings;
        // The settings snapshot and pick are guarded by settingLock.
        String homeStyle;
        OpenAppsColour openAppsColour = OpenAppsColour.WHITE;
        boolean knowsOpenAppsColour;
        SettingPick settingPick;
        // Home transfers belong to the writer. A fresh connection has no lastHome or in-progress parts.
        HomeState lastHome;
        HomeTransfer homeTransfer;
        long homeStarted;
        boolean homeScheduled;
        // The app list on this connection, guarded by the connection: a list is running (the first one starts with
        // the session), an apps_changed is waiting for a list, and that list is planned.
        boolean listing = true, changed, scheduled;
        long listStarted = System.nanoTime();
        String refreshId;
        volatile Listing refresh;

        Connection(SocketChannel channel) { this.channel = channel; }

        void send(JsonObject message) throws IOException {
            message.addProperty("protocol", protocol(minor));
            byte[] bytes = wireBytes(message);
            if (bytes.length > MAX_MESSAGE) throw new IOException("outgoing message too large");
            synchronized (writeLock) {
                writeStarted = System.nanoTime();
                writing = true;
                try {
                    var buffer = ByteBuffer.wrap(bytes);
                    while (buffer.hasRemaining()) channel.write(buffer);
                } finally {
                    writing = false;
                }
            }
        }

        /** Blocks for the next well-formed message. Malformed lines are skipped; an oversized one drops the link. */
        JsonObject read() throws IOException {
            while (true) {
                while (input.hasRemaining()) {
                    byte next = input.get();
                    if (next == '\n') {
                        lastReceived = System.nanoTime();
                        var message = parse(ByteBuffer.wrap(line, 0, length));
                        length = 0;
                        if (message != null) return message;
                        continue;
                    }
                    if (length >= MAX_MESSAGE) throw new IOException("oversized message from the app helper");
                    if (length == line.length) line = Arrays.copyOf(line, Math.min(MAX_MESSAGE, line.length * 2));
                    line[length++] = next;
                }
                input.clear();
                int read = channel.read(input);
                input.flip();
                if (read < 0) throw new IOException("the app helper closed the connection");
            }
        }

        private static JsonObject parse(ByteBuffer bytes) {
            try {
                var reader = new JsonReader(new StringReader(StandardCharsets.UTF_8.newDecoder().decode(bytes).toString()));
                reader.setStrictness(Strictness.STRICT);
                var value = JsonParser.parseReader(reader);
                if (reader.peek() != JsonToken.END_DOCUMENT || !(value instanceof JsonObject object)) return null;
                String version = text(object, "protocol");
                if (version == null || !version.matches("aresos-shell/1\\.\\d{1,3}")) return null;
                return object;
            } catch (RuntimeException | IOException malformed) {
                LOG.log(System.Logger.Level.WARNING, "Ignored a malformed message from the AresOS app helper");
                return null;
            }
        }

        void expire() {
            expired = true;
            close();
        }

        void close() {
            try { channel.close(); }
            catch (IOException ignored) { }
        }
    }
}

package dev.aresos.test;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import dev.aresos.AresOs;
import dev.aresos.client.AresOsClient;
import dev.aresos.client.AresOsMenuScreen;
import dev.aresos.client.HomeScreen;
import dev.aresos.client.ShellFocusClient;
import dev.aresos.client.WorldSearchScreen;
import dev.aresos.client.launch.LinuxAppLauncher;
import dev.aresos.config.AppDefinition;
import dev.aresos.shell.FakeHelper;
import dev.aresos.shell.ShellClient;
import dev.aresos.test.mixin.AppsTestAccess;
import dev.aresos.test.mixin.KeyboardTestAccess;
import net.fabricmc.fabric.api.client.gametest.v1.FabricClientGameTest;
import net.fabricmc.fabric.api.client.gametest.v1.context.ClientGameTestContext;
import net.fabricmc.fabric.api.client.gametest.v1.screenshot.TestScreenshotOptions;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.worldselection.WorldCreationUiState;
import net.minecraft.client.input.KeyEvent;
import org.lwjgl.glfw.GLFW;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static dev.aresos.test.HotbarAppMarksClientGameTest.frame;
import static dev.aresos.test.WalkInLogosClientGameTest.command;
import static dev.aresos.test.WorldSearchClientGameTest.click;
import static dev.aresos.test.WorldSearchClientGameTest.escape;
import static dev.aresos.test.WorldSearchClientGameTest.search;

public final class HomeStyleClientGameTest implements FabricClientGameTest {
    private static final String STYLE = "Home style…";
    private static final String PICTURE = "Picture";
    private static final String INSTRUCTIONS = "Your world is saved and closed. Pick Minecraft world again to come back.";
    private static final String SAVING = "Saving your world…";
    private static final String UNCONFIRMED = "The change could not be confirmed.";
    private static final String UNAVAILABLE = "Home style settings are unavailable.";

    @Override public void runTest(ClientGameTestContext context) {
        var oldShell = AresOs.shell();
        var oldApps = AresOs.apps();
        try (var helper = new FakeHelper(Files.createDirectories(Path.of("p380e")))) {
            var shell = helper.client(ShellClient.Settings.DEFAULT);
            helper.minor = 3;
            helper.holdSettingReply = true;
            var caps = new ArrayList<>(helper.capabilities);
            caps.add("apps_state");
            helper.capabilities = List.copyOf(caps);
            helper.entries = List.of(FakeHelper.entry("same-name", "Home style: Picture", null));
            helper.launchState = "focused";
            var oldLauncher = context.computeOnClient(client -> {
                HomeScreen.forTests(true, null);
                AppsTestAccess.aresos$setShell(shell);
                AppsTestAccess.aresos$setApps(List.of());
                ShellFocusClient.register(shell);
                return AresOsClient.replaceLauncher(new LinuxAppLauncher(() -> shell));
            });
            try {
                shell.start();
                shell.awaitApps(Duration.ofSeconds(10));
                try (var world = context.worldBuilder().adjustSettings(settings -> {
                    settings.setGameMode(WorldCreationUiState.SelectedGameMode.SURVIVAL);
                    settings.setAllowCommands(true);
                }).create()) {
                    command(context, world, "aresos desktop on");
                    world.getConnection().waitForChunksRender();
                    context.waitFor(HomeScreen::active);
                    HotbarAppMarksClientGameTest.fixture(context, world);
                    withoutSettings(context, helper);
                    menu(context);
                    caps.add("settings");
                    helper.capabilities = List.copyOf(caps);
                    helper.drop();
                    context.waitFor(client -> shell.settingView().available());
                    settings(helper, "white");
                    context.waitFor(client -> active(client.gui.screen(), "Open apps: White"));
                    var buttons = context.computeOnClient(client -> client.gui.screen().children().stream()
                            .filter(Button.class::isInstance).map(Button.class::cast)
                            .map(button -> button.getMessage().getString()).toList());
                    check(buttons.indexOf("Settings…") + 1 == buttons.indexOf(STYLE), "Home style must follow Settings");
                    screenshot(context, "380e-menu");
                    unavailableBeforePicking(context, helper, shell);
                    colours(context, helper, shell);
                    homeMenu(context, helper, shell);
                    searchAction(context, helper, shell);
                    check(context.computeOnClient(client -> client.getSingleplayerServer() != null),
                            "Only the supervisor can close the world");
                }
            } finally {
                context.runOnClient(client -> {
                    shell.close();
                    AresOsClient.replaceLauncher(oldLauncher);
                });
            }
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        } finally {
            context.runOnClient(client -> {
                AppsTestAccess.aresos$setShell(oldShell);
                AppsTestAccess.aresos$setApps(oldApps);
                HomeScreen.forTests(null, null);
            });
        }
        AresOs.LOGGER.info("380e home style, search and reported hotbar colours passed");
    }

    private static void withoutSettings(ClientGameTestContext context, FakeHelper helper) throws IOException {
        settings(helper, "gold");
        menu(context);
        check(context.computeOnClient(client -> client.gui.screen().children().stream()
                .filter(Button.class::isInstance).map(Button.class::cast).map(button -> button.getMessage().getString())
                .noneMatch(label -> label.equals(STYLE) || label.startsWith("Open apps:"))),
                "The old helper's menu showed a settings row");
        escape(context);
        search(context, helper, "picture");
        check(context.computeOnClient(client -> ((WorldSearchScreen) client.gui.screen()).note() != null),
                "The old helper's search showed Picture");
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        check(helper.received("set_setting").isEmpty(), "The old helper was sent a setting");
        escape(context);
    }

    private static void unavailableBeforePicking(ClientGameTestContext context, FakeHelper helper, ShellClient shell)
            throws IOException {
        click(context, STYLE);
        status(context, INSTRUCTIONS);
        var caps = helper.capabilities;
        int lists = helper.received("list_apps").size();
        helper.capabilities = caps.stream().filter(capability -> !capability.equals("settings")).toList();
        helper.drop();
        context.waitFor(client -> helper.received("list_apps").size() > lists && !shell.settingView().available());
        context.waitFor(client -> !active(client.gui.screen(), PICTURE));
        check(context.computeOnClient(client -> widget(client.gui.screen(), UNAVAILABLE) != null),
                "Lost settings grant left the save-and-close instructions");
        check(helper.received("set_setting").isEmpty(), "Opening Home style sent a setting");
        helper.capabilities = caps;
        helper.drop();
        context.waitFor(client -> shell.settingView().available());
        settings(helper, "white");
        context.getInput().pressKey(InputConstants.KEY_ESCAPE);
        context.waitForScreen(AresOsMenuScreen.class);
        context.waitFor(client -> active(client.gui.screen(), "Open apps: White"));
    }

    private static void colours(ClientGameTestContext context, FakeHelper helper, ShellClient shell) throws IOException {
        helper.event("apps_state", Map.of("apps", List.of(Map.of("id", "front", "windows", 1, "active", true,
                "hidden", false))));
        context.waitFor(client -> shell.appWindows().containsKey("front"));
        String[] labels = {"White", "Green", "Diamond", "Gold", "White"};
        int[] rgb = {0xffffff, 0x55ff55, 0x55ffff, 0xffaa00, 0xffffff};
        for (int step = 0; step < rgb.length - 1; step++) {
            String button = "Open apps: " + labels[step];
            if (step == 0) click(context, button);
            else {
                focus(context, button);
                enter(context, GLFW.GLFW_REPEAT);
                check(shell.settingView().colourEnabled(), "Repeated Enter stepped the colour");
                enter(context, GLFW.GLFW_RELEASE);
                space(context, GLFW.GLFW_REPEAT);
                check(shell.settingView().colourEnabled(), "Repeated Space stepped the colour");
                space(context, GLFW.GLFW_RELEASE);
                context.getInput().pressKey(InputConstants.KEY_RETURN);
            }
            var pick = request(context, helper, step);
            helper.replyToSetting(pick, null);
            helper.settingResult(pick, "saved", "The open-app colour was saved.");
            escape(context);
            expectPixel(context, rgb[step], "before the settings report");
            settings(helper, FakeHelper.string(pick, "value"));
            int next = step + 1;
            context.waitFor(client -> shell.settingView().colourEnabled());
            expectPixel(context, rgb[next], "after the settings report");
            if (labels[next].equals("Gold")) screenshot(context, "380e-open-app-gold");
            menu(context);
            check(context.computeOnClient(client -> active(client.gui.screen(), "Open apps: " + labels[next])),
                    "The menu did not show " + labels[next]);
        }
    }

    private static void homeMenu(ClientGameTestContext context, FakeHelper helper, ShellClient shell) throws IOException {
        focus(context, STYLE);
        enter(context, GLFW.GLFW_PRESS);
        status(context, INSTRUCTIONS);
        check(focused(context, PICTURE), "Keyboard opening did not focus Picture for the held-Enter check");
        enter(context, GLFW.GLFW_REPEAT);
        check(!shell.settingView().saving(), "Holding Enter after opening Home style picked Picture");
        enter(context, GLFW.GLFW_RELEASE);
        check(focused(context, PICTURE), "Picture lost its focus before the held-Space check");
        space(context, GLFW.GLFW_REPEAT);
        check(!shell.settingView().saving(), "Holding Space after opening Home style picked Picture");
        space(context, GLFW.GLFW_RELEASE);
        check(context.computeOnClient(client -> widget(client.gui.screen(), "✓ Minecraft world") != null
                && !active(client.gui.screen(), "✓ Minecraft world")), "Minecraft world should be marked as current");
        screenshot(context, "380e-home-style");
        enter(context, GLFW.GLFW_PRESS);
        var first = request(context, helper, 4);
        status(context, SAVING);
        screenshot(context, "380e-saving");
        helper.replyToSetting(first, null);
        String refusal = "Could not confirm the home search is ready. Try Picture again.";
        helper.settingResult(first, "unchanged", refusal);
        status(context, refusal);
        check(focused(context, PICTURE), "Picture lost its focus on refusal");
        enter(context, GLFW.GLFW_REPEAT);
        check(!shell.settingView().saving(), "Repeated Enter resent a refused pick of Picture");
        enter(context, GLFW.GLFW_RELEASE);
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        var second = request(context, helper, 5);
        check(!first.get("id").equals(second.get("id")), "Explicit retry reused the original request");
        helper.replyToSetting(second, null);
        context.getInput().pressKey(InputConstants.KEY_ESCAPE);
        context.waitForScreen(AresOsMenuScreen.class);
        click(context, STYLE);
        status(context, SAVING);
        click(context, PICTURE);
        check(helper.received("set_setting").size() == 6, "Esc or reopening repeated Picture");
        helper.drop();
        status(context, UNCONFIRMED);
        context.waitFor(client -> shell.settingView().available());
        settings(helper, "white");
        context.waitFor(client -> active(client.gui.screen(), PICTURE));
        check(helper.received("set_setting").size() == 6, "The helper reconnect repeated Picture");
        context.getInput().pressKey(InputConstants.KEY_ESCAPE);
        context.waitForScreen(AresOsMenuScreen.class);
        escape(context);
    }

    private static void searchAction(ClientGameTestContext context, FakeHelper helper, ShellClient shell) throws IOException {
        search(context, helper, "");
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        check(context.computeOnClient(client -> client.gui.screen() instanceof WorldSearchScreen)
                && helper.received("set_setting").size() == 6, "Empty Super search acted on Enter");
        escape(context);
        for (String word : List.of("home", "style", "world", "minecraft", "picture")) {
            search(context, helper, word);
            check(context.computeOnClient(client -> {
                var screen = (WorldSearchScreen) client.gui.screen();
                return screen.note() == null && screen.found().isEmpty() && !screen.pictureFramed();
            }), "The sole Picture match was missing or framed by itself for " + word);
            if (word.equals("minecraft")) screenshot(context, "380e-world-search");
            escape(context);
        }
        context.runOnClient(client -> AppsTestAccess.aresos$setApps(List.of(new AppDefinition("same-name",
                "Home style: Picture", List.of(), "minecraft:paper", false, "helper", null, null))));
        search(context, helper, "picture");
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        context.waitFor(client -> !helper.received("open_app").isEmpty());
        check("same-name".equals(FakeHelper.string(helper.received("open_app").getFirst(), "app_id"))
                && helper.received("set_setting").size() == 6, "The same-named app lost its own row");

        search(context, helper, "picture");
        context.getInput().pressKey(InputConstants.KEY_DOWN);
        check(context.computeOnClient(client -> ((WorldSearchScreen) client.gui.screen()).pictureFramed()),
                "Down did not frame Picture alongside the matching app");
        context.runOnClient(client -> AppsTestAccess.aresos$setApps(List.of()));
        context.waitFor(client -> ((WorldSearchScreen) client.gui.screen()).found().isEmpty());
        check(context.computeOnClient(client -> !((WorldSearchScreen) client.gui.screen()).pictureFramed()),
                "The rebuilt search framed Picture without another Down");
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        check(context.computeOnClient(client -> client.gui.screen() instanceof WorldSearchScreen)
                && helper.received("set_setting").size() == 6, "Enter picked Picture after the matching app disappeared");
        context.getInput().pressKey(InputConstants.KEY_DOWN);
        enter(context, GLFW.GLFW_REPEAT);
        check(context.computeOnClient(client -> client.gui.screen() instanceof WorldSearchScreen)
                && helper.received("set_setting").size() == 6, "Repeated Enter picked the framed search result");
        enter(context, GLFW.GLFW_RELEASE);
        context.getInput().pressKey(InputConstants.KEY_RETURN);
        var pick = request(context, helper, 6);
        check("home".equals(FakeHelper.string(pick, "name")) && "picture".equals(FakeHelper.string(pick, "value")),
                "Search sent the wrong operation");
        status(context, SAVING);
        helper.replyToSetting(pick, null);
        String line = "Your home changes when Minecraft has closed.";
        helper.settingResult(pick, "pending", line);
        status(context, line);
        context.getInput().pressKey(InputConstants.KEY_ESCAPE);
        context.waitForScreen(WorldSearchScreen.class);
        escape(context);
        settings(helper, "white");
        context.waitFor(client -> shell.settingView().pictureEnabled());
        search(context, helper, "picture");
        clickSoleSearchResult(context);
        var clicked = request(context, helper, 7);
        check("home".equals(FakeHelper.string(clicked, "name")) && "picture".equals(FakeHelper.string(clicked, "value")),
                "Clicking the unframed Picture row sent the wrong operation");
        check(helper.received("open_app").size() == 1, "The home style action launched an app");
    }

    private static void clickSoleSearchResult(ClientGameTestContext context) {
        double[] at = context.computeOnClient(client -> {
            var screen = (WorldSearchScreen) client.gui.screen();
            var box = screen.children().stream().filter(EditBox.class::isInstance).map(EditBox.class::cast)
                    .findFirst().orElseThrow();
            var window = client.getWindow();
            return new double[] {(box.getX() + box.getWidth() / 2.0) * window.getScreenWidth() / window.getGuiScaledWidth(),
                    (box.getBottom() + 14.0) * window.getScreenHeight() / window.getGuiScaledHeight()};
        });
        context.getInput().setCursorPos(at[0], at[1]);
        context.waitTick();
        context.getInput().pressMouse(0);
    }

    private static void enter(ClientGameTestContext context, int action) {
        key(context, GLFW.GLFW_KEY_ENTER, action);
    }

    private static void space(ClientGameTestContext context, int action) {
        key(context, GLFW.GLFW_KEY_SPACE, action);
    }

    private static void key(ClientGameTestContext context, int key, int action) {
        context.runOnClient(client -> ((KeyboardTestAccess) client.keyboardHandler)
                .aresos$keyPress(client.getWindow().handle(), action, new KeyEvent(key, 0, 0)));
    }

    private static boolean focused(ClientGameTestContext context, String label) {
        return context.computeOnClient(client -> client.gui.screen().getFocused() instanceof AbstractWidget child
                && child.getMessage().getString().equals(label));
    }

    private static void focus(ClientGameTestContext context, String label) {
        for (int i = 0; i < 10 && !focused(context, label); i++) context.getInput().pressKey(InputConstants.KEY_TAB);
        check(focused(context, label), "Tab did not focus " + label);
    }

    private static void settings(FakeHelper helper, String colour) throws IOException {
        helper.event("settings", Map.of("home", "minecraft", "open-apps", colour));
    }

    private static JsonObject request(ClientGameTestContext context, FakeHelper helper, int index) {
        context.waitFor(client -> helper.received("set_setting").size() > index);
        return helper.received("set_setting").get(index);
    }

    private static void menu(ClientGameTestContext context) {
        context.getInput().pressKey(InputConstants.KEY_ESCAPE);
        context.waitForScreen(AresOsMenuScreen.class);
    }

    private static AbstractWidget widget(Screen screen, String label) {
        if (screen == null) return null;
        return screen.children().stream().filter(AbstractWidget.class::isInstance).map(AbstractWidget.class::cast)
                .filter(child -> child.getMessage().getString().equals(label)).findFirst().orElse(null);
    }

    private static boolean active(Screen screen, String label) {
        var child = widget(screen, label);
        return child != null && child.active;
    }

    private static void status(ClientGameTestContext context, String line) {
        context.waitFor(client -> widget(client.gui.screen(), line) != null);
    }

    private static void expectPixel(ClientGameTestContext context, int expected, String label) {
        int actual = frame(context).slot(0, 1, 0);
        check(actual == expected, "%s: hotbar edge expected #%06x, got #%06x".formatted(label, expected, actual));
    }

    private static void screenshot(ClientGameTestContext context, String name) {
        var directory = Path.of(System.getProperty("aresos.repoDir"), "reviews", "380-style-switch", "screenshots");
        context.takeScreenshot(TestScreenshotOptions.of(name).withDestinationDir(directory));
    }

    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
}

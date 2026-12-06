package dev.aresos.shell;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

class ShellSettingsTest {
    @TempDir Path directory;
    private FakeHelper helper;
    private ShellClient client;
    private final AtomicInteger barriers = new AtomicInteger();

    @BeforeEach void startHelper() throws Exception {
        helper = new FakeHelper(directory);
        helper.minor = 3;
        helper.holdSettingReply = true;
        var caps = new ArrayList<>(helper.capabilities);
        caps.add("settings");
        helper.capabilities = caps;
    }

    @AfterEach void close() throws Exception {
        if (client != null) client.close();
        helper.close();
    }

    private void connect(Duration timeout) throws Exception {
        client = new ShellClient(helper.path, FakeHelper.INSTANCE, FakeHelper.NONCE, FakeHelper.fast(), timeout);
        client.addListener(new ShellClient.Listener() {
            @Override public void search() { barriers.incrementAndGet(); }
        });
        client.start();
        client.awaitApps(Duration.ofSeconds(5));
        helper.raw(example("settings-event").toString());
        readThrough();
    }

    private void connect() throws Exception { connect(ShellClient.SETTING_TIMEOUT); }

    private void readThrough() throws Exception {
        int next = barriers.get() + 1;
        helper.event("shell_search", Map.of());
        FakeHelper.await(() -> barriers.get() == next, "the reader passed the settings messages");
    }

    private JsonObject requestAt(int index) throws InterruptedException {
        FakeHelper.await(() -> helper.received("set_setting").size() > index, "settings request " + index);
        return helper.received("set_setting").get(index);
    }

    private void settings(String home, String colour) throws Exception {
        helper.event("settings", Map.of("home", home, "open-apps", colour));
        readThrough();
    }

    @Test void helloAndOnePictureRequestMatchTheProtocol() throws Exception {
        connect();
        assertTrue(helper.received("hello").getFirst().getAsJsonArray("capabilities").contains(new JsonPrimitive("settings")));
        assertTrue(client.pickPicture());
        var sent = requestAt(0).deepCopy();
        var fixture = example("set-setting-request");
        sent.add("id", fixture.get("id"));
        assertEquals(fixture, sent);

        assertTrue(client.settingView().saving());
        assertFalse(client.pickPicture(), "a second click must not send a second pick");
        client.cycleOpenAppsColour();
        var accepted = example("set-setting-reply");
        accepted.add("id", requestAt(0).get("id"));
        helper.raw(accepted.toString());
        readThrough();
        assertTrue(client.settingView().saving(), "acceptance is not the outcome");
        assertEquals(1, helper.received("set_setting").size());

        var result = example("setting-result-event");
        result.add("request_id", requestAt(0).get("id"));
        helper.raw(result.toString());
        readThrough();
        assertEquals(FakeHelper.string(result, "text"), client.settingView().homeMessage());
        assertFalse(client.settingView().saving());
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"saved", "pending", "unchanged"})
    void homeShowsTheHelperLineAndOnlyAnExplicitRepeatCanSend(String result) throws Exception {
        connect();
        assertTrue(client.pickPicture());
        var first = requestAt(0);
        helper.replyToSetting(first, null);
        String line = "Outcome from the helper for " + result;
        helper.settingResult(first, result, line);
        readThrough();
        assertEquals(line, client.settingView().homeMessage());
        assertFalse(client.settingView().saving(), "the helper has given an outcome");
        assertEquals(1, helper.received("set_setting").size());
        // After pending the supervisor answers an explicit retry itself (REVIEW-PR2, blocking 2); only saved ends picking.
        boolean repeat = !"saved".equals(result);
        assertEquals(repeat, client.settingView().pictureEnabled());
        if (repeat) {
            assertTrue(client.pickPicture());
            var second = requestAt(1);
            assertNotEquals(first.get("id"), second.get("id"));
            helper.replyToSetting(second, null);
            helper.settingResult(first, "saved", "A late result for the old request");
            readThrough();
            assertTrue(client.settingView().saving(), "an old result must not end the new wait");
        }
    }

    @ParameterizedTest
    @ValueSource(booleans = {false, true})
    void pendingAllowsAnExplicitRetryWithoutANewSnapshot(boolean replaceHelper) throws Exception {
        connect();
        assertTrue(client.pickPicture());
        var first = requestAt(0);
        helper.replyToSetting(first, null);
        readThrough();
        assertFalse(client.pickPicture(), "an accepted request is still in flight before its result");
        String pending = "Your home changes when Minecraft has closed.";
        helper.settingResult(first, "pending", pending);
        readThrough();
        assertEquals(pending, client.settingView().homeMessage());
        if (replaceHelper) {
            helper.drop();
            FakeHelper.await(() -> helper.received("list_apps").size() == 2, "replacement hello and app list");
            assertFalse(client.pickPicture(), "the replacement has not reported its settings yet");
            settings("picture", "white");
            assertFalse(client.pickPicture(), "the helper did not report Minecraft");
            settings("minecraft", "white");
            assertEquals(pending, client.settingView().homeMessage());
        }
        assertEquals(1, helper.received("set_setting").size());
        // The same helper sends no settings event when a stop is called off, because its snapshot did not change.
        assertTrue(client.pickPicture(), "an explicit retry after pending must not wait for a new snapshot");
        assertNotEquals(first.get("id"), requestAt(1).get("id"));
    }

    @Test void theHelperLineCanUseItsFullProtocolLength() throws Exception {
        connect();
        assertTrue(client.pickPicture());
        var pick = requestAt(0);
        helper.replyToSetting(pick, null);
        String text = "𐐷".repeat(399) + ".";
        helper.settingResult(pick, "unchanged", text);
        readThrough();
        assertEquals(text, client.settingView().homeMessage());
    }

    @Test void refusalAndUnknownResultMakeNoPromise() throws Exception {
        connect();
        assertTrue(client.pickPicture());
        helper.replyToSetting(requestAt(0), "Another settings change is still running.");
        readThrough();
        assertEquals("Another settings change is still running.", client.settingView().homeMessage());
        assertTrue(client.pickPicture());

        var request = requestAt(1);
        helper.replyToSetting(request, null);
        var wrong = request.deepCopy();
        wrong.addProperty("name", "open-apps");
        helper.settingResult(wrong, "saved", "A different setting");
        readThrough();
        assertTrue(client.settingView().saving());
        helper.settingResult(request, "future", "An unknown outcome");
        readThrough();
        assertEquals("The change could not be confirmed.", client.settingView().homeMessage());
        assertTrue(client.settingView().pictureEnabled());
    }

    @Test void missingResultExpiresAtTheDeadline() throws Exception {
        assertEquals(Duration.ofSeconds(90), ShellClient.SETTING_TIMEOUT);
        connect(Duration.ofMillis(600));
        assertTrue(client.pickPicture());
        helper.replyToSetting(requestAt(0), null);
        FakeHelper.await(() -> !client.settingView().saving(), "the result deadline");
        assertEquals("The change could not be confirmed.", client.settingView().homeMessage());
        assertTrue(client.settingView().pictureEnabled());
        assertEquals(1, helper.received("set_setting").size());
    }

    @Test void replacementNeverReplaysTheRequest() throws Exception {
        connect();
        assertTrue(client.pickPicture());
        var first = requestAt(0);
        helper.replyToSetting(first, null);
        readThrough();
        helper.drop();
        FakeHelper.await(() -> helper.received("list_apps").size() == 2, "replacement hello and app list");
        FakeHelper.await(() -> client.settingView().available(), "the settings grant on the replacement");
        settings("minecraft", "white");
        assertEquals("The change could not be confirmed.", client.settingView().homeMessage());
        assertFalse(client.settingView().saving());
        assertEquals(1, helper.received("set_setting").size());
        assertTrue(client.pickPicture());
        assertNotEquals(first.get("id"), requestAt(1).get("id"));
    }

    @Test void aQueuedPickCannotMoveToTheReplacementConnection() throws Exception {
        connect();
        var blocked = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        assertTrue(client.later(() -> {
            blocked.countDown();
            try { release.await(); }
            catch (InterruptedException stopped) { Thread.currentThread().interrupt(); }
        }));
        try {
            assertTrue(blocked.await(5, TimeUnit.SECONDS));
            assertTrue(client.pickPicture());
            helper.drop();
            FakeHelper.await(() -> helper.received("list_apps").size() == 2, "replacement hello and app list");
            FakeHelper.await(() -> client.settingView().available(), "the settings grant on the replacement");
            assertEquals("The change could not be confirmed.", client.settingView().homeMessage());
        } finally {
            release.countDown();
        }
        var drained = new CountDownLatch(1);
        assertTrue(client.later(drained::countDown));
        assertTrue(drained.await(5, TimeUnit.SECONDS));
        int heartbeats = helper.received("heartbeat").size();
        client.heartbeatNow();
        FakeHelper.await(() -> helper.received("heartbeat").size() > heartbeats, "the replacement read past the queued pick");
        assertTrue(helper.received("set_setting").isEmpty());
    }

    @Test void aHelperWithoutTheGrantCannotEnableEitherSetting() throws Exception {
        helper.capabilities = helper.capabilities.stream().filter(capability -> !capability.equals("settings")).toList();
        connect();
        assertFalse(client.settingView().available());
        assertFalse(client.pickPicture());
        client.cycleOpenAppsColour();
        settings("minecraft", "gold");
        assertEquals(OpenAppsColour.WHITE, client.settingView().colour());
        assertTrue(helper.received("set_setting").isEmpty());
    }

    @Test void unknownSnapshotCannotChangeAColourOrAuthoriseAPick() throws Exception {
        connect();
        settings("minecraft", "gold");
        settings("future", "future");
        assertEquals(OpenAppsColour.GOLD, client.settingView().colour());
        assertFalse(client.pickPicture());
        assertFalse(client.settingView().colourEnabled());
        client.cycleOpenAppsColour();
        assertTrue(helper.received("set_setting").isEmpty());
        settings("minecraft", "green");
        assertEquals(OpenAppsColour.GREEN, client.settingView().colour());
        assertTrue(client.settingView().pictureEnabled());
        assertTrue(client.settingView().colourEnabled());
    }

    @Test void colourCyclesOnlyFromReportedSnapshotsInEitherOrder() throws Exception {
        connect();
        String[] colours = {"white", "green", "diamond", "gold", "white"};
        for (int step = 0; step < colours.length - 1; step++) {
            client.cycleOpenAppsColour();
            var pick = requestAt(step);
            assertEquals("open-apps", FakeHelper.string(pick, "name"));
            assertEquals(colours[step + 1], FakeHelper.string(pick, "value"));
            helper.replyToSetting(pick, null);
            readThrough();
            assertEquals(colours[step], client.settingView().colour().value);
            assertFalse(client.settingView().colourEnabled());
            client.cycleOpenAppsColour();
            if (step % 2 == 0) {
                helper.settingResult(pick, "saved", "The open-app colour was saved.");
                readThrough();
                assertEquals(colours[step], client.settingView().colour().value);
                assertFalse(client.settingView().colourEnabled());
                settings("minecraft", colours[step + 1]);
            } else {
                settings("minecraft", colours[step + 1]);
                assertFalse(client.settingView().colourEnabled());
                helper.settingResult(pick, "saved", "The open-app colour was saved.");
                readThrough();
            }
            assertEquals(colours[step + 1], client.settingView().colour().value);
            assertTrue(client.settingView().colourEnabled());
            assertEquals(step + 1, helper.received("set_setting").size());
        }
    }

    private static JsonObject example(String name) throws Exception {
        try (var reader = new InputStreamReader(ShellSettingsTest.class.getResourceAsStream("/shell-1.3/" + name + ".json"),
                StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(reader).getAsJsonObject();
        }
    }
}

package dev.aresos.client;

import dev.aresos.AresOs;
import dev.aresos.item.AppItems;
import net.minecraft.client.Minecraft;
import net.minecraft.world.item.ItemStack;
import org.lwjgl.glfw.GLFW;

import java.util.ArrayDeque;

public final class AppInput {
    private static boolean useHeld;
    // Each queued Use press carries whether it can report a mouse click if no app shortcut consumes it.
    private static final ArrayDeque<Boolean> pendingUsePresses = new ArrayDeque<>();

    private AppInput() { }

    public static ItemStack heldApp(Minecraft client) {
        if (client.player == null) return ItemStack.EMPTY;
        if (client.player.getMainHandItem().is(AppItems.APP)) return client.player.getMainHandItem();
        if (client.player.getOffhandItem().is(AppItems.APP)) return client.player.getOffhandItem();
        return ItemStack.EMPTY;
    }

    public static void onUseInput(Minecraft client, int action, boolean mouse) {
        if (action == GLFW.GLFW_RELEASE) {
            useHeld = false;
        } else if (action == GLFW.GLFW_PRESS && !useHeld) {
            useHeld = true;
            if (client.gui.screen() != null || client.gui.overlay() != null
                    || client.gameMode == null || client.player == null || client.player.isSpectator()) return;
            var shell = AresOs.shell();
            pendingUsePresses.addLast(mouse && HomePointer.canPickWorld(client)
                    && shell != null && shell.canPickWorld());
        }
    }

    public static boolean consumeAppUse(Minecraft client) {
        // Vanilla has applied queued hotbar keys by startUseItem; raw input still sees the old slot.
        Boolean pick = pendingUsePresses.pollFirst();
        ItemStack app = heldApp(client);
        if (app.isEmpty()) {
            if (Boolean.TRUE.equals(pick)) HomePointer.worldPicked(client);
            return false;
        }
        if (pick != null) AresOsClient.launch(app.get(AppItems.APP_ID));
        return true;
    }

    /** Focus moved to or from another window, so the button's release may never arrive here. */
    public static void reset() {
        useHeld = false;
        pendingUsePresses.clear();
    }

    public static void endTick(Minecraft client) {
        // Vanilla can skip item use while another use is in progress. A held shortcut still belongs to the app.
        if (!pendingUsePresses.isEmpty() && heldApp(client).isEmpty()) {
            for (boolean pick : pendingUsePresses) {
                if (pick) HomePointer.worldPicked(client);
            }
        }
        pendingUsePresses.clear();
    }
}

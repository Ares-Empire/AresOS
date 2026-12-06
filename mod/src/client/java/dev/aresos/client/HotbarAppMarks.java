package dev.aresos.client;

import dev.aresos.AresOs;
import dev.aresos.item.AppItems;
import dev.aresos.mode.LiveMode;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;

/** Running app indicators on the world's own hotbar. */
public final class HotbarAppMarks {
    // The muted interior of the stock slot with its 6% fill.
    private static final int MINIMIZED_VEIL = 0x66343215;
    private static final int SIZE = 16;
    private static final int STEP = 20;
    private static final int SLOTS = 9;

    private HotbarAppMarks() { }

    /** Extract the marks and keep the same minimized flags for the item pass if the helper updates mid-frame. */
    public static int backgrounds(Minecraft client, GuiGraphicsExtractor graphics) {
        if (!HomeScreen.active(client) || client.getCameraEntity() != client.player
                || !LiveMode.isLive(true, client.gameMode.getPlayerMode())) return 0;
        var shell = AresOs.shell();
        if (shell == null) return 0;
        var snapshot = shell.openAppsSnapshot();
        var windows = snapshot.windows();
        if (windows.isEmpty()) return 0;
        int rgb = snapshot.colour().rgb;

        int minimized = 0;
        var inventory = client.player.getInventory();
        int left = firstSlotX(graphics);
        int y = graphics.guiHeight() - 19;
        for (int slot = 0; slot < SLOTS; slot++) {
            var item = inventory.getItem(slot);
            if (!item.is(AppItems.APP)) continue;
            var id = item.get(AppItems.APP_ID);
            var state = id == null ? null : windows.get(id);
            if (state == null) continue;

            int x = left + slot * STEP;
            boolean hidden = !state.active() && state.hidden();
            int fill = tint(state.active() ? 217 : hidden ? 15 : 77, rgb);
            int edge = tint(state.active() ? 255 : hidden ? 140 : 191, rgb);
            graphics.fill(x + 1, y + 1, x + SIZE - 1, y + SIZE - 1, fill);
            if (hidden) {
                minimized |= 1 << slot;
                dashedEdge(graphics, x, y, fill, edge);
            } else {
                graphics.fill(x, y, x + SIZE, y + 1, edge);
                graphics.fill(x, y + SIZE - 1, x + SIZE, y + SIZE, edge);
                graphics.fill(x, y + 1, x + 1, y + SIZE - 1, edge);
                graphics.fill(x + SIZE - 1, y + 1, x + SIZE, y + SIZE - 1, edge);
            }
        }
        return minimized;
    }

    public static void veil(GuiGraphicsExtractor graphics, int x, int y, int minimized) {
        if (minimized == 0) return;
        int offset = x - firstSlotX(graphics);
        if (offset < 0 || offset >= SLOTS * STEP || offset % STEP != 0
                || (minimized & (1 << (offset / STEP))) == 0) return;
        // Generated app icons fit the inner 14 pixels. Leaving the rim clear keeps the dashes at full strength.
        graphics.fill(x + 1, y + 1, x + SIZE - 1, y + SIZE - 1, MINIMIZED_VEIL);
    }

    private static int firstSlotX(GuiGraphicsExtractor graphics) {
        return graphics.guiWidth() / 2 - 88;
    }

    private static int tint(int alpha, int rgb) {
        return alpha << 24 | rgb;
    }

    private static void dashedEdge(GuiGraphicsExtractor graphics, int x, int y, int fill, int edge) {
        for (int start = 0; start < SIZE; start += 2) {
            int color = start % 4 == 0 ? edge : fill;
            graphics.fill(x + start, y, x + start + 2, y + 1, color);
            graphics.fill(x + start, y + SIZE - 1, x + start + 2, y + SIZE, color);
            int top = y + Math.max(1, start);
            int bottom = y + Math.min(SIZE - 1, start + 2);
            graphics.fill(x, top, x + 1, bottom, color);
            graphics.fill(x + SIZE - 1, top, x + SIZE, bottom, color);
        }
    }
}

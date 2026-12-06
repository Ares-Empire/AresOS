package dev.aresos.client;

import dev.aresos.AresOs;
import dev.aresos.shell.ShellClient.SettingView;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.MultiLineTextWidget;
import net.minecraft.client.gui.layouts.FrameLayout;
import net.minecraft.client.gui.layouts.LinearLayout;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/** The helper's answer stays with the pick even when this screen goes away. */
final class HomeStyleScreen extends Screen {
    static final Component ROW = Component.literal("Home style…");
    static final Component PICTURE = Component.literal("Home style: Picture");
    private static final Component INSTRUCTIONS = Component.literal(
            "Your world is saved and closed. Pick Minecraft world again to come back.");
    private static final Component SAVING = Component.literal("Saving your world…");
    private static final Component UNAVAILABLE = Component.literal("Home style settings are unavailable.");

    private final Screen parent;
    private LinearLayout layout;
    private Button picture;
    private MultiLineTextWidget detail;

    HomeStyleScreen(Screen parent) {
        super(Component.literal("Home style"));
        this.parent = parent;
    }

    static SettingView settings() {
        var shell = AresOs.shell();
        return shell == null ? SettingView.UNAVAILABLE : shell.settingView();
    }

    @Override protected void init() {
        layout = LinearLayout.vertical().spacing(4);
        layout.defaultCellSetting().alignHorizontallyCenter();
        layout.addChild(new MultiLineTextWidget(title, font), settings -> settings.paddingBottom(8));
        int buttonWidth = Math.min(200, width - 16);
        var minecraftWorld = layout.addChild(Button.builder(Component.literal("✓ Minecraft world"), button -> { })
                .width(buttonWidth).build());
        minecraftWorld.active = false;
        picture = layout.addChild(Button.builder(Component.literal("Picture"), button -> {
            var shell = AresOs.shell();
            if (shell != null) shell.pickPicture();
            tick();
        }).width(buttonWidth).build());
        detail = layout.addChild(new MultiLineTextWidget(INSTRUCTIONS, font)
                .setMaxWidth(width - 32).setCentered(true), settings -> settings.paddingTop(8));
        layout.visitWidgets(this::addRenderableWidget);
        tick();
        repositionElements();
    }

    @Override protected void repositionElements() {
        layout.arrangeElements();
        FrameLayout.alignInRectangle(layout, 0, 0, width, height, 0.5f, 0.25f);
    }

    @Override public void tick() {
        var settings = settings();
        picture.active = settings.pictureEnabled();
        var message = settings.saving() ? SAVING
                : settings.homeMessage() != null ? Component.literal(settings.homeMessage())
                : settings.available() ? INSTRUCTIONS : UNAVAILABLE;
        if (!message.equals(detail.getMessage())) {
            detail.setMessage(message);
            repositionElements();
        }
    }

    @Override public void onClose() { minecraft.gui.setScreen(parent); }

    @Override public boolean isPauseScreen() { return false; }
}

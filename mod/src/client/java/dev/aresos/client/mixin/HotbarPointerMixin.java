package dev.aresos.client.mixin;

import dev.aresos.client.HomePointer;
import dev.aresos.client.HotbarAppMarks;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.Hud;
import net.minecraft.client.renderer.RenderPipelines;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Hud.class)
public abstract class HotbarPointerMixin {
    @Shadow private ItemStack lastToolHighlight;
    @Shadow private int toolHighlightTimer;

    @Unique private int aresos$minimizedSlots;

    // Vanilla has extracted the bar here and is about to put the selected frame over it.
    @Inject(method = "extractItemHotbar", at = @At(value = "FIELD",
            target = "Lnet/minecraft/client/gui/Hud;HOTBAR_SELECTION_SPRITE:Lnet/minecraft/resources/Identifier;"))
    private void aresos$appSlots(GuiGraphicsExtractor graphics, DeltaTracker delta, CallbackInfo ci) {
        aresos$minimizedSlots = HotbarAppMarks.backgrounds(Minecraft.getInstance(), graphics);
    }

    // The item and its pickup transform are finished, and the count and cooldown are about to be drawn.
    @Inject(method = "extractSlot", at = @At(value = "INVOKE",
            target = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;itemDecorations(Lnet/minecraft/client/gui/Font;Lnet/minecraft/world/item/ItemStack;II)V"))
    private void aresos$minimizedVeil(GuiGraphicsExtractor graphics, int x, int y, DeltaTracker delta,
                                     Player player, ItemStack stack, int seed, CallbackInfo ci) {
        HotbarAppMarks.veil(graphics, x, y, aresos$minimizedSlots);
    }

    @Inject(method = "extractItemHotbar", at = @At("TAIL"))
    private void aresos$hover(GuiGraphicsExtractor graphics, DeltaTracker delta, CallbackInfo ci) {
        int slot = HomePointer.hoveredSlot(Minecraft.getInstance());
        if (slot >= 0) graphics.blitSprite(RenderPipelines.GUI_TEXTURED,
                Identifier.withDefaultNamespace("hud/hotbar_selection"),
                graphics.guiWidth() / 2 - 92 + slot * 20, graphics.guiHeight() - 23, 24, 23);
    }

    // Reuse the game's name line, including its font, rarity, backdrop and position. Hover never changes the held slot.
    @Redirect(method = "extractSelectedItemName", at = @At(value = "FIELD",
            target = "Lnet/minecraft/client/gui/Hud;lastToolHighlight:Lnet/minecraft/world/item/ItemStack;"))
    private ItemStack aresos$hoverName(Hud hud) {
        var client = Minecraft.getInstance();
        int slot = HomePointer.hoveredSlot(client);
        return slot < 0 ? lastToolHighlight : client.player.getInventory().getItem(slot);
    }

    @Redirect(method = "extractSelectedItemName", at = @At(value = "FIELD",
            target = "Lnet/minecraft/client/gui/Hud;toolHighlightTimer:I"))
    private int aresos$hoverNameTime(Hud hud) {
        return HomePointer.hoveredSlot(Minecraft.getInstance()) < 0 ? toolHighlightTimer : 10;
    }
}

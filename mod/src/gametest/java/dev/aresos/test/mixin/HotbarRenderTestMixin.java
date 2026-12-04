package dev.aresos.test.mixin;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import dev.aresos.test.HotbarAppMarksClientGameTest;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(GuiGraphicsExtractor.class)
public abstract class HotbarRenderTestMixin {
    @Inject(method = "item(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/item/ItemStack;III)V",
            at = @At("RETURN"))
    private void aresos$itemExtracted(LivingEntity entity, ItemStack stack, int x, int y, int seed, CallbackInfo ci) {
        HotbarAppMarksClientGameTest.itemExtracted(stack);
    }

    @Inject(method = "blitSprite(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Lnet/minecraft/resources/Identifier;IIII)V",
            at = @At("HEAD"), cancellable = true)
    private void aresos$reviewBackground(RenderPipeline pipeline, Identifier sprite, int x, int y, int width, int height,
                                         CallbackInfo ci) {
        if (HotbarAppMarksClientGameTest.reviewBackground((GuiGraphicsExtractor) (Object) this, sprite, x, y, width, height))
            ci.cancel();
    }
}

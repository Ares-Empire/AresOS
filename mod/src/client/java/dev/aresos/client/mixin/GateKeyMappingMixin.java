package dev.aresos.client.mixin;

import com.mojang.blaze3d.platform.InputConstants;
import dev.aresos.client.WalkInClient;
import net.minecraft.client.KeyMapping;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(KeyMapping.class)
public abstract class GateKeyMappingMixin {
    @Shadow protected InputConstants.Key key;

    @Inject(method = "setDown", at = @At("HEAD"), cancellable = true)
    private void aresos$holdMovement(boolean down, CallbackInfo ci) {
        if (down && WalkInClient.blocksMovement((KeyMapping) (Object) this, key)) ci.cancel();
    }
}

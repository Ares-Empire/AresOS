package dev.aresos.client.mixin;

import net.minecraft.client.player.LocalPlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(LocalPlayer.class)
public interface GatePlayerAccess {
    @Accessor("autoJumpTime") void aresos$autoJumpTime(int ticks);
}

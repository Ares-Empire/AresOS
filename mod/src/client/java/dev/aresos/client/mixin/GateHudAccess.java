package dev.aresos.client.mixin;

import net.minecraft.client.gui.Hud;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(Hud.class)
public interface GateHudAccess {
    @Accessor("overlayMessageString") Component aresos$gateOverlayMessage();
    @Accessor("overlayMessageTime") void aresos$gateOverlayTime(int ticks);
}

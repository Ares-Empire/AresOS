package dev.aresos.client.mixin;

import net.minecraft.client.KeyMapping;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(KeyMapping.class)
public interface GateKeyMappingAccess {
    @Accessor("isDown") void aresos$setDownDirectly(boolean down);
}

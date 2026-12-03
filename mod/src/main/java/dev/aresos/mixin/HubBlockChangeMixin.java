package dev.aresos.mixin;

import dev.aresos.hub.HubData;
import dev.aresos.zone.Placing;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(LevelChunk.class)
public abstract class HubBlockChangeMixin {
    @Inject(method = "setBlockState", at = @At("RETURN"))
    private void aresos$releaseChangedBlock(BlockPos pos, BlockState state, int flags,
                                           CallbackInfoReturnable<BlockState> ci) {
        BlockState previous = ci.getReturnValue();
        // A light's level and water are edits. Other same-kind changes can be ordinary neighbour updates.
        if (previous != null && previous != state && (previous.getBlock() != state.getBlock() || previous.is(Blocks.LIGHT))
                && ((LevelChunk)(Object)this).getLevel() instanceof ServerLevel level && !Placing.writing(level, pos)) {
            HubData.blockChanged(level, pos);
        }
    }
}

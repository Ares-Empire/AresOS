package dev.aresos.zone;

import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LightBlock;
import net.minecraft.world.level.block.state.BlockState;

import java.util.Optional;

/**
 * The one way the mod changes a block it builds or takes down (HUB.md 3.4): the flat home's pad and roads, the
 * town's logos and the gates he builds with {@code /aresos logo} all go through {@link #set}. The rule lives here and
 * nowhere else:
 * <ul>
 *   <li>Where the mod's record holds no block, it places only on untouched ground: air, or grass or dirt with air
 *       above it. Anything else is his. A caller may ask for less (the pad goes on grass only), never for more.</li>
 *   <li>Where the record holds a block, it replaces or removes it only while that block still stands there.</li>
 * </ul>
 * It returns what it did, which the caller records: the hub in {@code hub.dat}, a hand-built gate in
 * {@code zones.dat}. An external edit releases the recorded block. Town entrances also remember its position.
 */
public final class Placing {
    /** One block the mod set: where, the block it placed and the block that stood there before, as block IDs. */
    public record Change(BlockPos pos, String block, String before) { }

    private record Write(ServerLevel level, BlockPos pos) { }
    private static final ThreadLocal<Write> WRITING = new ThreadLocal<>();

    public static boolean writing(ServerLevel level, BlockPos pos) {
        var write = WRITING.get();
        return write != null && write.level() == level && write.pos().equals(pos);
    }

    private Placing() { }

    /**
     * Sets {@code next} at {@code pos}, if the mod may. {@code recorded} is the block the mod's record says stands
     * there, or null when the record holds none. Returns the change, or empty when the block is not the mod's to
     * change: then nothing happened.
     */
    public static Optional<Change> set(ServerLevel level, BlockPos pos, String recorded, BlockState next, int flags) {
        var state = level.getBlockState(pos);
        if (recorded == null ? !untouched(level, pos, state) : !still(state, recorded)) return Optional.empty();
        if (!write(level, pos, state, next, flags)) return Optional.empty();
        return Optional.of(new Change(pos.immutable(), id(next), id(state)));
    }

    /** For a checked entrance transaction, which has already proved ownership and saved the full old state. */
    static boolean setExactly(ServerLevel level, BlockPos pos, BlockState expected, BlockState next) {
        return level.getBlockState(pos) == expected
                && write(level, pos, expected, next, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE
                        | Block.UPDATE_SUPPRESS_DROPS | Block.UPDATE_SKIP_ON_PLACE)
                && level.getBlockState(pos) == next;
    }

    private static boolean write(ServerLevel level, BlockPos pos, BlockState before, BlockState next, int flags) {
        var previous = WRITING.get();
        WRITING.set(new Write(level, pos));
        try {
            return level.setBlock(pos, next, flags) || before == next;
        } finally {
            if (previous == null) WRITING.remove();
            else WRITING.set(previous);
        }
    }

    /** {@link #set} with every update a placed block normally causes. */
    public static Optional<Change> set(ServerLevel level, BlockPos pos, String recorded, BlockState next) {
        return set(level, pos, recorded, next, Block.UPDATE_ALL);
    }

    /** Air, or open ground the world was made of: grass or dirt with nothing standing on it. */
    public static boolean untouched(ServerLevel level, BlockPos pos, BlockState state) {
        if (state.isAir()) return true;
        return (state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.DIRT)) && level.getBlockState(pos.above()).isAir();
    }

    /**
     * True while the block in the world is the one the mod recorded: the same block, and a light still at full level
     * and dry, as the mod places them (a changed level or water in it is his edit). Other properties, such as a
     * mushroom block's faces, follow the neighbours and are not his edits.
     */
    public static boolean still(BlockState state, String recorded) {
        return id(state).equals(recorded) && (!state.is(Blocks.LIGHT)
                || state.getValue(LightBlock.LEVEL) == LightBlock.MAX_LEVEL && !state.getValue(LightBlock.WATERLOGGED));
    }

    /** A block's ID as the records save it, for example {@code minecraft:gold_block}. */
    public static String id(BlockState state) { return BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString(); }

    /** The plain state of a recorded block ID; air for an ID this game does not know. */
    public static BlockState state(String id) {
        return Optional.ofNullable(Identifier.tryParse(id)).flatMap(BuiltInRegistries.BLOCK::getOptional).orElse(Blocks.AIR).defaultBlockState();
    }
}

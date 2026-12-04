package dev.aresos.zone;

import dev.aresos.hub.HubData;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.HugeMushroomBlock;
import net.minecraft.world.level.block.PipeBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.BlockState;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/** The checked block and display changes of one explicit town command. */
public final class EntranceChange {
    private static final BlockState AIR = Blocks.AIR.defaultBlockState();

    private EntranceChange() { }

    public record Source(HubData.Logo logo, GatePlan plan, Map<BlockPos, BlockState> cells, Set<BlockPos> edits, Set<BlockPos> saved,
                         Map<BlockPos, BlockState> cleared, Optional<UUID> sign) { }

    public record Target(HubData.Logo logo, AppZone zone, Map<BlockPos, BlockState> blocks, Entity sign) { }

    /** Reads the whole entrance, including holes. Only the recorded original mat ground may be restored. */
    public static Source read(ServerLevel level, HubData.Logo logo, GatePlan plan) throws IOException {
        var cells = plan.entranceCells();
        var signCell = BlockPos.containing(plan.sign().position());
        var inspection = Neighbors.footprint(cells, 2);
        inspection.addAll(Neighbors.footprint(List.of(signCell), 2));
        if (!GateBuilder.loaded(level, inspection)) throw notLoaded();

        var inspected = Entrance.inspect(level, logo, plan);
        var originalMat = new LinkedHashMap<BlockPos, BlockState>();
        for (var ground : logo.gate().ground()) {
            var state = Placing.state(ground.block());
            if (!plan.doormat().contains(ground.pos()) || !naturalGround(state))
                throw new IOException("Unknown original ground at " + ground.pos().toShortString() + ".");
            originalMat.put(ground.pos(), state);
        }
        var allowed = Set.copyOf(cells);
        for (var recorded : logo.gate().placed()) if (!allowed.contains(recorded.pos()))
            throw new IOException("The entrance has a recorded block outside its bounds at " + recorded.pos().toShortString() + ".");

        var before = new LinkedHashMap<BlockPos, BlockState>();
        var cleared = new LinkedHashMap<BlockPos, BlockState>();
        for (var pos : cells) {
            var state = level.getBlockState(pos);
            if (state.hasBlockEntity() || level.getBlockEntity(pos) != null)
                throw new IOException("There is a block entity " + blockAt(state, pos) + ". Move it away first.");
            if (!portable(level, pos, state))
                throw new IOException("Logo could disturb neighboring " + blockAt(state, pos) + ". This block cannot be moved safely.");
            before.put(pos, state);
            var next = AIR;
            if (plan.doormat().contains(pos)) {
                next = originalMat.get(pos);
                if (next == null) {
                    if (!naturalGround(state)) throw new IOException("No original ground is recorded under " + blockAt(state, pos) + ".");
                    next = state;
                }
            }
            cleared.put(pos, next);
        }
        var sign = logo.gate().sign().map(level::getEntity).filter(entity -> GateBuilder.made(level, entity, plan.sign())).map(Entity::getUUID);
        return new Source(logo, plan, before, inspected.edits(), Set.copyOf(inspected.logo().his().orElseThrow()), cleared, sign);
    }

    private static boolean portable(ServerLevel level, BlockPos pos, BlockState state) {
        if (!state.getFluidState().isEmpty()) return false;
        var type = state.getBlock().getClass();
        return state.is(Blocks.LIGHT) || type == StairBlock.class || type == SlabBlock.class
                || type == RotatedPillarBlock.class || type == HugeMushroomBlock.class
                || Neighbors.inert(level, pos, state, false);
    }

    public static boolean naturalGround(BlockState state) { return state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.DIRT); }

    public static String blockAt(BlockState state, BlockPos pos) { return Placing.id(state) + " at " + pos.toShortString(); }

    private static GateBuilder.NotLoaded notLoaded() { return new GateBuilder.NotLoaded("The entrance isn't loaded. Go nearer, then retry."); }

    /** Every destination is checked against this same view, including both halves of an exchange. */
    public static GateBuilder.Gone gone(Collection<Source> sources, Set<String> zones) {
        var blocks = new LinkedHashMap<BlockPos, BlockState>();
        var signs = new HashSet<UUID>();
        var discarded = new HashSet<UUID>();
        for (var source : sources) {
            blocks.putAll(source.cleared());
            source.logo().gate().sign().ifPresent(signs::add);
            source.sign().ifPresent(discarded::add);
        }
        return new GateBuilder.Gone(blocks, zones, blocks.keySet(), signs, discarded);
    }

    /** Check the source while its original states and entities are still in the world. */
    public static void checkSource(ServerLevel level, Source source, GateBuilder.Gone gone) throws IOException {
        checkOccupants(level, source.plan(), gone);
        var changed = difference(level, source.cleared()).keySet();
        checkNeighbors(level, gone.blocks().keySet(), changed, lightChanges(level, changed, source.cleared()), gone);
    }

    /** Compose an ordinary prepared gate with his rotated edits. The ground record belongs to the new site. */
    public static Target target(GateBuilder.Prepared build, GateBuilder.Gone gone, Source carried,
                                String place, GatePicture picture, Set<BlockPos> formerGrass) {
        var plan = build.plan();
        var blocks = new LinkedHashMap<>(build.placed());
        var edits = new LinkedHashMap<BlockPos, BlockState>();
        var saved = new HashSet<BlockPos>();
        if (carried != null) {
            var from = carried.plan();
            var rotation = rotation(from.outward(), plan.outward());
            for (var pos : carried.edits()) {
                var delta = pos.subtract(from.origin());
                var outward = from.outward();
                var right = outward.getClockWise();
                int depth = delta.getX() * outward.getStepX() + delta.getZ() * outward.getStepZ();
                int column = delta.getX() * right.getStepX() + delta.getZ() * right.getStepZ();
                var target = plan.at(depth, column, delta.getY());
                edits.put(target, carried.cells().get(pos).rotate(rotation));
                if (carried.saved().contains(pos) || plan.doormat().contains(target)) saved.add(target);
            }
        }
        blocks.putAll(edits);
        // Normal placement hides mushroom faces between adjacent blocks of the same kind.
        blocks.replaceAll((pos, state) -> {
            if (edits.containsKey(pos) || !(state.getBlock() instanceof HugeMushroomBlock)) return state;
            var shaped = state;
            for (var direction : Direction.values()) {
                var near = pos.relative(direction);
                var neighbor = blocks.get(near);
                if (neighbor == null) neighbor = gone.state(build.level(), near);
                if (neighbor.is(state.getBlock()))
                    shaped = shaped.setValue(PipeBlock.PROPERTY_BY_DIRECTION.get(direction), false);
            }
            return shaped;
        });
        var placed = new ArrayList<AppZone.Placed>();
        var ground = new ArrayList<AppZone.Placed>();
        for (var entry : blocks.entrySet()) {
            var pos = entry.getKey();
            if (!edits.containsKey(pos)) placed.add(new AppZone.Placed(pos, Placing.id(entry.getValue())));
            if (plan.doormat().contains(pos)) ground.add(new AppZone.Placed(pos, Placing.id(gone.state(build.level(), pos))));
        }
        var grass = plan.floor().stream().filter(pos -> {
            var state = gone.state(build.level(), pos);
            return state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.DIRT) && formerGrass.contains(pos);
        }).toList();
        var gate = new AppZone.Gate(placed, ground, Optional.of(build.sign().getUUID()), grass);
        var logo = new HubData.Logo(build.zone().app(), place, picture.hash(), GatePicture.CONVERTER, plan.sign().name(),
                Optional.ofNullable(plan.sign().shortName()), build.zone().id(), gate, Optional.of(List.copyOf(saved)));
        var zone = new AppZone(logo.zone(), logo.app(), plan.dimension(), plan.nicheMin(), plan.nicheMax(),
                plan.exit(), blocks.entrySet().stream().filter(entry -> !entry.getValue().isAir()).map(Map.Entry::getKey).toList());
        return new Target(logo, zone, blocks, build.sign());
    }

    private static Rotation rotation(Direction from, Direction to) {
        if (from == to) return Rotation.NONE;
        if (from.getClockWise() == to) return Rotation.CLOCKWISE_90;
        if (from.getOpposite() == to) return Rotation.CLOCKWISE_180;
        return Rotation.COUNTERCLOCKWISE_90;
    }

    public static void checkOccupants(ServerLevel level, GatePlan plan, GateBuilder.Gone gone) throws IOException {
        var cells = new ArrayList<>(plan.entranceCells());
        cells.add(BlockPos.containing(plan.sign().position()));
        if (!GateBuilder.loaded(level, Neighbors.footprint(cells, 2))) throw notLoaded();
        var hub = HubData.get(level.getServer());
        var signs = new HashSet<>(gone.discarded());
        for (var logo : hub.logos()) {
            var sign = logo.gate().sign().map(level::getEntity).orElse(null);
            if (sign != null && hub.sign(logo).filter(planSign -> GateBuilder.made(level, sign, planSign)).isPresent())
                signs.add(sign.getUUID());
        }
        var entity = Neighbors.occupant(level, cells, signs);
        if (entity != null) throw new IOException("An entity occupies the entrance: "
                + BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()) + " at " + entity.blockPosition().toShortString()
                + ". Move it away, then retry.");
    }

    private static Map<BlockPos, BlockState> difference(ServerLevel level, Map<BlockPos, BlockState> desired) {
        var changes = new LinkedHashMap<BlockPos, BlockState>();
        desired.forEach((pos, state) -> {
            if (level.getBlockState(pos) != state) changes.put(pos, state);
        });
        return changes;
    }

    private static List<BlockPos> lightChanges(ServerLevel level, Collection<BlockPos> writes, Map<BlockPos, BlockState> next) {
        return writes.stream().filter(pos -> level.getBlockState(pos).getLightEmission() != next.get(pos).getLightEmission()).toList();
    }

    private static void checkNeighbors(ServerLevel level, Set<BlockPos> own, Collection<BlockPos> writes,
                                       List<BlockPos> lights, GateBuilder.Gone gone) throws IOException {
        var inspection = Neighbors.footprint(writes, 2);
        inspection.addAll(Neighbors.footprint(lights, GateBuilder.LIGHT_MELTS));
        if (!GateBuilder.loaded(level, inspection)) throw notLoaded();
        Neighbors.check(level, own, writes, 2, gone);
        Neighbors.check(level, own, lights, GateBuilder.LIGHT_MELTS, gone);
    }

    public static Writes checkWrites(ServerLevel level, GateBuilder.Gone gone, Collection<Target> targets) throws IOException {
        var finalStates = new LinkedHashMap<>(gone.blocks());
        for (var target : targets) finalStates.putAll(target.blocks());
        var next = difference(level, finalStates);
        var before = new LinkedHashMap<BlockPos, BlockState>();
        var zones = ZoneData.get(level.getServer());
        var foreign = zones.logoBlocks(level.dimension(), gone.zones());
        var hub = HubData.get(level.getServer());
        hub.fixed().blocks().forEach(block -> foreign.add(block.pos()));
        // A carried cell can match its destination exactly and still take ownership of someone else's block.
        for (var target : targets) {
            for (var pos : target.blocks().keySet()) if (foreign.contains(pos))
                throw new IOException("Another build owns the block at " + pos.toShortString() + ".");
        }
        for (var pos : next.keySet()) {
            if (!level.isInWorldBounds(pos) || !level.getWorldBorder().isWithinBounds(pos))
                throw new IOException("The entrance would cross the build limits at " + pos.toShortString() + ".");
            if (foreign.contains(pos)) throw new IOException("Another build owns the block at " + pos.toShortString() + ".");
            var state = level.getBlockState(pos);
            if (state.hasBlockEntity() || level.getBlockEntity(pos) != null)
                throw new IOException("There is a block entity " + blockAt(state, pos) + ". Move it away first.");
            before.put(pos, state);
        }
        zones.checkDoorwayWrites(level, next, gone.zones());
        checkNeighbors(level, finalStates.keySet(), next.keySet(), lightChanges(level, next.keySet(), next), gone);
        return new Writes(level, before, next, targets.stream().map(Target::sign).toList());
    }

    /** Old signs and records stay until the writes and the apps file have succeeded. */
    public static final class Writes {
        private final ServerLevel level;
        private final Map<BlockPos, BlockState> before;
        private final Map<BlockPos, BlockState> after;
        private final List<Entity> signs;
        private final List<BlockPos> attempted = new ArrayList<>();
        private final List<Entity> added = new ArrayList<>();

        private Writes(ServerLevel level, Map<BlockPos, BlockState> before, Map<BlockPos, BlockState> after, List<Entity> signs) {
            this.level = level;
            this.before = before;
            this.after = after;
            this.signs = signs;
        }

        public void apply() throws IOException {
            for (var entry : after.entrySet()) {
                var pos = entry.getKey();
                if (level.getBlockState(pos) != before.get(pos))
                    throw new IOException("A block changed during the command at " + pos.toShortString() + ".");
                attempted.add(pos);
                if (!Placing.setExactly(level, pos, before.get(pos), entry.getValue()))
                    throw new IOException("Could not place a checked block at " + pos.toShortString() + ".");
            }
            for (var sign : signs) {
                if (!level.addFreshEntity(sign)) throw new IOException("Could not place the entrance sign.");
                added.add(sign);
            }
        }

        public boolean rollback() {
            added.forEach(Entity::discard);
            boolean restored = true;
            for (var pos : attempted.reversed())
                restored &= Placing.setExactly(level, pos, level.getBlockState(pos), before.get(pos));
            return restored;
        }
    }
}

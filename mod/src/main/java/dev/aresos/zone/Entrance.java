package dev.aresos.zone;

import dev.aresos.hub.HubData;
import dev.aresos.mixin.TextDisplayAccess;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/** Ownership of one standing town entrance. Only positions are saved. The world holds its states and contents. */
public final class Entrance {
    private Entrance() { }

    /** The positions that need saving, and all current edits including temporary occupation of empty cells. */
    public record Inspection(HubData.Logo logo, Set<BlockPos> edits) { }

    /** Infer missing fixed cells even if the chunk hook saw another edit before the first loaded visit. */
    public static Inspection inspect(ServerLevel level, HubData.Logo logo, GatePlan plan) throws GateBuilder.NotLoaded {
        var cells = plan.entranceCells();
        requireLoaded(level, cells);
        var recorded = new HashMap<BlockPos, String>();
        logo.gate().placed().forEach(block -> recorded.put(block.pos(), block.block()));
        // Geometry finds missing fixed cells. A recorded cell is judged against what its own converter laid.
        var fixed = new HashSet<>(plan.lights());
        logo.gate().ground().forEach(block -> fixed.add(block.pos()));
        int left = GateNumbers.doorLeft(plan.size());
        for (int u = left; u < left + GateNumbers.DOOR_WIDTH; u++) for (int v = 0; v < GateNumbers.DOOR_HEIGHT; v++)
            fixed.add(plan.at(GateNumbers.NICHE_DEPTH, u, v));

        var saved = new HashSet<>(logo.his().orElse(List.of()));
        var occupied = new HashSet<BlockPos>();
        for (var pos : cells) {
            var state = level.getBlockState(pos);
            var expected = recorded.get(pos);
            if (expected != null ? !Placing.still(state, expected) : fixed.contains(pos)) {
                saved.add(pos);
            } else if (expected == null) {
                if (plan.doormat().contains(pos) && EntranceChange.naturalGround(state)) saved.remove(pos);
                else if (!state.isAir()) occupied.add(pos);
            }
        }
        if (logo.his().isEmpty() || saved.size() != logo.his().get().size() || !saved.containsAll(logo.his().get()))
            logo = logo.withEdits(saved);
        occupied.addAll(saved);
        return new Inspection(logo, Set.copyOf(occupied));
    }

    private static void requireLoaded(ServerLevel level, Iterable<BlockPos> cells) throws GateBuilder.NotLoaded {
        if (!GateBuilder.loaded(level, cells)) throw new GateBuilder.NotLoaded("The entrance isn't loaded. Go nearer, then retry.");
    }

    /** Draws the difference only. A matching cell is adopted without a write, including a partial drawing after a crash. */
    public static HubData.Logo redraw(ServerLevel level, HubData.Logo old, GatePlan.Sign oldSign,
                                      GatePlan plan, GatePicture picture) throws IOException {
        var inspected = inspect(level, old, plan);
        var logo = inspected.logo();
        // A gate built without a mat never acquired the floor there.
        var mat = logo.gate().ground().stream().map(AppZone.Placed::pos).filter(plan.doormat()::contains).toList();
        var desired = GateBuilder.plannedBlocks(plan, mat);

        var cells = plan.entranceCells();
        var saved = new HashSet<>(logo.his().orElseThrow());
        var foreign = ZoneData.get(level.getServer()).logoBlocks(level.dimension(), Set.of());
        var otherTownBlocks = new HashSet<>(HubData.get(level.getServer()).blocks(level.dimension()).keySet());
        old.gate().placed().forEach(block -> otherTownBlocks.remove(block.pos()));
        foreign.addAll(otherTownBlocks);
        var writes = new LinkedHashMap<BlockPos, BlockState>();
        var before = new HashMap<BlockPos, BlockState>();
        var placed = new ArrayList<AppZone.Placed>();
        var air = Blocks.AIR.defaultBlockState();
        for (var pos : cells) {
            if (foreign.contains(pos)) continue;
            if (plan.doormat().contains(pos) && !mat.contains(pos)) continue;
            var next = desired.getOrDefault(pos, air);
            var current = level.getBlockState(pos);
            boolean same = next.isAir() ? current.isAir() : Placing.still(current, Placing.id(next));
            if (same) saved.remove(pos);
            else if (inspected.edits().contains(pos)) continue;
            else {
                writes.put(pos, next);
                before.put(pos, current);
            }
            if (!next.isAir()) placed.add(new AppZone.Placed(pos, Placing.id(next)));
        }

        checkWrites(level, logo, plan, writes);
        var sign = logo.gate().sign().map(level::getEntity).orElse(null);
        boolean owned = sign != null && (GateBuilder.made(level, sign, oldSign) || GateBuilder.made(level, sign, plan.sign()));
        if (!owned || !oldSign.equals(plan.sign())) {
            for (var pos : plan.signSpace()) if (!level.getBlockState(pos).isAir())
                throw new IOException("The sign needs space at " + pos.toShortString() + ".");
        }
        // Keep the doorway ID and the existing display. A display he edited or moved stays his.
        Entity added = null;
        if (!owned) {
            added = GateBuilder.sign(level, plan.sign());
            if (!level.addFreshEntity(added)) throw new IOException("The entrance's sign could not be placed.");
            sign = added;
        }
        var done = new ArrayList<BlockPos>();
        for (var entry : writes.entrySet()) {
            var pos = entry.getKey();
            if (Placing.set(level, pos, Placing.id(before.get(pos)), entry.getValue()).isEmpty()) {
                for (var back : done.reversed()) Placing.set(level, back, Placing.id(writes.get(back)), before.get(back));
                if (added != null) added.discard();
                throw new IOException("The entrance changed during the redraw at " + pos.toShortString() + ".");
            }
            done.add(pos);
        }
        if (owned && !oldSign.equals(plan.sign())) ((TextDisplayAccess)sign).aresos$setText(GateBuilder.text(plan.sign()));
        var gate = new AppZone.Gate(placed, logo.gate().ground(), Optional.of(sign.getUUID()), logo.gate().grass());
        return new HubData.Logo(logo.app(), logo.place(), picture.hash(), GatePicture.CONVERTER, plan.sign().name(),
                Optional.ofNullable(plan.sign().shortName()), logo.zone(), gate, Optional.of(List.copyOf(saved)));
    }

    private static void checkWrites(ServerLevel level, HubData.Logo logo, GatePlan plan,
                                    Map<BlockPos, BlockState> writes) throws IOException {
        var inspection = Neighbors.footprint(writes.keySet(), 2);
        var lights = plan.lights().stream().filter(writes::containsKey).toList();
        inspection.addAll(Neighbors.footprint(lights, GateBuilder.LIGHT_MELTS));
        inspection.addAll(plan.signSpace());
        requireLoaded(level, inspection);
        for (var pos : writes.keySet()) if (!level.isInWorldBounds(pos) || !level.getWorldBorder().isWithinBounds(pos))
            throw new IOException("The entrance would cross the build limits at " + pos.toShortString() + ".");
        var filled = writes.entrySet().stream().filter(entry -> !entry.getValue().isAir()).map(Map.Entry::getKey).toList();
        var zones = ZoneData.get(level.getServer());
        var zone = new AppZone(logo.zone(), logo.app(), plan.dimension(), plan.nicheMin(), plan.nicheMax(), plan.exit(), filled);
        var hub = HubData.get(level.getServer());
        var exempt = zones.zones().stream().anyMatch(existing -> hub.made(logo, existing)) ? Set.of(logo.zone()) : Set.<String>of();
        String conflict = zones.conflict(zone, exempt);
        if (conflict != null) throw new IOException(conflict);
        for (var other : zones.zones()) {
            if (!other.dimension().equals(level.dimension()) || exempt.contains(other.id())) continue;
            var trigger = other.box();
            if (filled.stream().anyMatch(pos -> new AABB(pos).intersects(trigger)))
                throw new IOException("The new picture would obstruct the doorway of " + other.app() + ".");
            var floor = BlockPos.containing(other.exit().position()).below();
            var next = writes.get(floor);
            if (next != null && level.getBlockState(floor).isFaceSturdy(level, floor, Direction.UP)
                    && (!next.isFaceSturdy(level, floor, Direction.UP) || next.is(Blocks.MAGMA_BLOCK)))
                throw new IOException("The new picture would remove the floor under the return point of " + other.app() + ".");
        }
        if (Neighbors.occupant(level, filled, Set.of()) != null)
            throw new IOException("An entity occupies a cell the new picture needs.");
        for (var entry : writes.entrySet()) {
            if (!entry.getValue().isAir()) continue;
            for (var direction : Direction.values()) {
                var neighbor = entry.getKey().relative(direction);
                if (!level.getFluidState(neighbor).isEmpty())
                    throw new IOException("Removing a block could release fluid at " + neighbor.toShortString() + ".");
            }
        }
        Neighbors.checkRedraw(level, writes.keySet(), lights);
    }
}

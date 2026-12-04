package dev.aresos.zone;

import com.mojang.serialization.Codec;
import dev.aresos.AresOs;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.saveddata.SavedData;
import net.minecraft.world.level.saveddata.SavedDataType;
import net.minecraft.world.phys.AABB;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

public final class ZoneData extends SavedData {
    /** The contents of {@code data/aresos/zones.dat}. */
    public static final Codec<ZoneData> CODEC = AppZone.CODEC.listOf().fieldOf("zones")
            .xmap(ZoneData::new, data -> List.copyOf(data.zones)).codec();
    private static final SavedDataType<ZoneData> TYPE = new SavedDataType<>(AresOs.id("zones"),
            () -> new ZoneData(List.of()), CODEC, null);
    private final List<AppZone> zones;

    private ZoneData(List<AppZone> zones) { this.zones = new ArrayList<>(zones); }
    public static ZoneData get(MinecraftServer server) { return server.getDataStorage().computeIfAbsent(TYPE); }
    public List<AppZone> zones() { return List.copyOf(zones); }

    /** Positions recorded to other logos, including older wall and floor logos without a gate record. */
    Set<BlockPos> logoBlocks(ResourceKey<Level> dimension, Set<String> leaving) {
        var blocks = new HashSet<BlockPos>();
        for (var zone : zones) {
            if (!zone.dimension().equals(dimension) || leaving.contains(zone.id())) continue;
            blocks.addAll(zone.blocks());
            zone.gate().ifPresent(gate -> gate.placed().forEach(block -> blocks.add(block.pos())));
        }
        return blocks;
    }

    void checkLogoWrites(ResourceKey<Level> dimension, Set<BlockPos> writes, Set<String> leaving) throws IOException {
        var foreign = logoBlocks(dimension, leaving);
        for (var pos : writes) if (foreign.contains(pos))
            throw new IOException("Another logo owns the block at " + pos.toShortString() + ". No blocks changed.");
    }

    /** Protect standing doorways against the actual block changes of a redraw or an entrance command. */
    void checkDoorwayWrites(ServerLevel level, Map<BlockPos, BlockState> writes, Set<String> exempt) throws IOException {
        var filled = writes.entrySet().stream().filter(entry -> !entry.getValue().isAir()).map(Map.Entry::getKey).toList();
        for (var other : zones) {
            if (!other.dimension().equals(level.dimension()) || exempt.contains(other.id())) continue;
            var trigger = other.box();
            if (filled.stream().anyMatch(pos -> new AABB(pos).intersects(trigger)))
                throw new IOException("The entrance change would obstruct the doorway of " + other.app() + ".");
            var floor = BlockPos.containing(other.exit().position()).below();
            var next = writes.get(floor);
            if (next != null && level.getBlockState(floor).isFaceSturdy(level, floor, Direction.UP)
                    && (!next.isFaceSturdy(level, floor, Direction.UP) || next.is(Blocks.MAGMA_BLOCK)))
                throw new IOException("The entrance change would remove the floor under the return point of " + other.app() + ".");
        }
    }

    /** Ownership is a saved coordinate and block ID, never membership of the colour palette. */
    public java.util.Map<net.minecraft.core.BlockPos, String> gateBlocks(net.minecraft.resources.ResourceKey<net.minecraft.world.level.Level> dimension) {
        var blocks = new java.util.HashMap<net.minecraft.core.BlockPos, String>();
        for (var zone : zones) if (zone.dimension().equals(dimension))
            zone.gate().ifPresent(gate -> gate.placed().forEach(placed -> blocks.put(placed.pos(), placed.block())));
        return blocks;
    }

    /** The entity IDs of every gate's sign. */
    public java.util.Set<java.util.UUID> signs() {
        return zones.stream().flatMap(zone -> zone.gate().flatMap(AppZone.Gate::sign).stream())
                .collect(java.util.stream.Collectors.toUnmodifiableSet());
    }

    public String conflict(AppZone candidate) { return conflict(candidate, java.util.Set.of()); }

    /** {@link #conflict} as if the zones with these IDs were gone (their gates come down first). */
    public String conflict(AppZone candidate, java.util.Set<String> leaving) {
        return conflict(candidate, leaving, List.of());
    }

    /** Include the full footprints of other doors planned in the same command. */
    public String conflict(AppZone candidate, java.util.Set<String> leaving, List<AppZone> arriving) {
        if (candidate.touchesPlayer(candidate.exit().position())) return "Stand fully outside the zone to save its exit point.";
        if (candidate.blocksExit(candidate.exit())) return "Logo would obstruct its own exit point. Leave standing space clear.";
        for (var zone : zones) if (!leaving.contains(zone.id())) {
            String refusal = conflictBetween(candidate, zone);
            if (refusal != null) return refusal;
        }
        for (var zone : arriving) {
            String refusal = conflictBetween(candidate, zone);
            if (refusal != null) return refusal;
        }
        return null;
    }

    private static String conflictBetween(AppZone candidate, AppZone zone) {
        if (!zone.dimension().equals(candidate.dimension())) return null;
        if (zone.box().intersects(candidate.box())) return "Zone overlaps " + zone.app() + ". Remove or move that zone first.";
        if (zone.touchesPlayer(candidate.exit().position()) || candidate.touchesPlayer(zone.exit().position()))
            return "Zone would cover an exit point. Leave space outside both zones.";
        if (candidate.blocksExit(zone.exit()) || zone.blocksExit(candidate.exit()))
            return "Logo blocks would obstruct an exit point. Leave standing space clear outside both zones.";
        return null;
    }

    public void add(AppZone zone) {
        String conflict = conflict(zone);
        if (conflict != null) throw new IllegalArgumentException(conflict);
        zones.add(zone); setDirty();
    }

    public int remove(java.util.function.Predicate<AppZone> predicate) {
        int before = zones.size(); zones.removeIf(predicate);
        if (before != zones.size()) setDirty();
        return before - zones.size();
    }
}

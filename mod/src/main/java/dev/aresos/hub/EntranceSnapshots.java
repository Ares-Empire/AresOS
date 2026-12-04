package dev.aresos.hub;

import dev.aresos.zone.EntranceChange;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.NbtUtils;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.LevelResource;

import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.util.Collection;
import java.util.Comparator;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

/** Recovery files for explicit entrance changes. Their block states are the pre-command world. */
final class EntranceSnapshots {
    private static final int KEEP = 20;

    private EntranceSnapshots() { }

    static Path write(ServerLevel level, Collection<EntranceChange.Source> sources,
                      Map<String, Place> destinations, HubData hub) throws IOException {
        var world = level.getServer().getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
        var directory = TownSeal.file(world).resolveSibling("entrance-snapshots");
        Files.createDirectories(directory);
        long now = System.currentTimeMillis();
        var snapshot = new CompoundTag();
        snapshot.putInt("DataVersion", SharedConstants.getCurrentVersion().dataVersion().version());
        snapshot.putLong("time", now);
        snapshot.putString("dimension", level.dimension().identifier().toString());
        var entrances = new ListTag();
        for (var source : sources) {
            var logo = source.logo();
            var entrance = new CompoundTag();
            entrance.putString("app", logo.app());
            entrance.putString("place", logo.place());
            entrance.put("logo", HubData.Logo.CODEC.encodeStart(NbtOps.INSTANCE, logo).getOrThrow());
            var cells = new ListTag();
            source.cells().forEach((pos, state) -> add(cells, pos, state));
            entrance.put("cells", cells);
            var next = destinations.get(logo.app());
            if (next != null) entrance.putString("next_place", next.name());
            entrances.add(entrance);
        }
        snapshot.put("entrances", entrances);
        var sites = new ListTag();
        destinations.forEach((app, place) -> {
            var site = new CompoundTag();
            site.putString("app", app);
            site.putString("place", place.name());
            var cells = new ListTag();
            for (var cell : hub.plan(place, "?", null).entranceCells()) add(cells, cell, level.getBlockState(cell));
            site.put("cells", cells);
            sites.add(site);
        });
        snapshot.put("destinations", sites);

        var file = directory.resolve(String.format(Locale.ROOT, "%019d-%s.dat", now, UUID.randomUUID()));
        var temporary = Files.createTempFile(directory, "entrance-", ".tmp");
        try {
            NbtIo.writeCompressed(snapshot, temporary);
            try (var channel = FileChannel.open(temporary, StandardOpenOption.WRITE)) {
                channel.force(true);
            }
            Files.move(temporary, file, StandardCopyOption.ATOMIC_MOVE);
            // Persist each directory entry on Linux, including the first creation of the snapshot folder.
            if (directory.getFileSystem().supportedFileAttributeViews().contains("posix")) {
                for (var parent = directory; parent.startsWith(world); parent = parent.getParent()) {
                    try (var channel = FileChannel.open(parent, StandardOpenOption.READ)) {
                        channel.force(true);
                    }
                    if (parent.equals(world)) break;
                }
            }
        } finally {
            Files.deleteIfExists(temporary);
        }
        return file;
    }

    static void prune(Path file) throws IOException {
        try (var files = Files.list(file.getParent())) {
            var old = files.filter(path -> !path.equals(file) && path.getFileName().toString().matches("[0-9]{19}-[a-f0-9-]{36}\\.dat"))
                    .sorted(Comparator.reverseOrder()).skip(KEEP - 1).toList();
            for (var path : old) Files.deleteIfExists(path);
        }
    }

    private static void add(ListTag cells, BlockPos pos, BlockState state) {
        var cell = new CompoundTag();
        cell.put("pos", BlockPos.CODEC.encodeStart(NbtOps.INSTANCE, pos).getOrThrow());
        cell.put("state", NbtUtils.writeBlockState(state));
        cells.add(cell);
    }
}

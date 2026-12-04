package dev.aresos.test;

import dev.aresos.config.AppDefinition;
import dev.aresos.config.AppsConfig;
import dev.aresos.hub.HubData;
import dev.aresos.hub.HubLayout;
import dev.aresos.hub.Place;
import dev.aresos.hub.Town;
import dev.aresos.hub.TownKeeper;
import dev.aresos.hub.TownMoves;
import dev.aresos.hub.TownSeal;
import dev.aresos.world.DesktopWorld;
import dev.aresos.zone.AppZone;
import dev.aresos.zone.GatePicture;
import dev.aresos.zone.GatePlan;
import dev.aresos.zone.Placing;
import dev.aresos.zone.ZoneData;
import net.fabricmc.fabric.api.gametest.v1.GameTest;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtIo;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/** Run these against the explicit commands in a throwaway server game-test world. */
public final class EntranceCommandReviewGameTests {
    private static final String BATCH = "aresos-test:entrance_carry";
    private static final int TIMEOUT = ChunkWaits.LOAD_TICKS + 1000;
    private static final String A = "review-first", B = "review-second", WALL = "review-wall";
    private static final GatePicture PICTURE = GatePicture.plain("red_concrete", HubLayout.SIZE);

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aSwapCannotClaimAMatchingCarriedPixelFromAnotherLogo(GameTestHelper helper) {
        inTown(helper, 47400, t -> {
            // An older manual wall record overlaps a transparent front-layer cell at the destination.
            var from = t.plan(A).at(-1, 0, 0);
            var pixel = t.plan(B).at(-1, 0, 0);
            var near = pixel.relative(t.plan(B).outward().getOpposite());
            var exit = near.relative(t.plan(B).outward().getOpposite(), 2);
            var wall = new AppZone(UUID.randomUUID().toString(), WALL, t.level.dimension(),
                    near, near, AppZone.exit(t.level.dimension(), Vec3.atBottomCenterOf(exit), new AABB(near)), List.of(pixel));
            var zoneData = ZoneData.get(t.level.getServer());
            zoneData.add(wall);
            var red = Placing.state("minecraft:red_concrete");
            t.level.setBlockAndUpdate(from, red);
            t.level.setBlockAndUpdate(pixel, red);
            var saved = t.states();
            var records = t.hub.logos();
            var zones = zoneData.zones();
            var swap = t.swap();
            t.check(!swap.done() && swap.line().contains("owns the block") && records.equals(t.hub.logos())
                    && saved.equals(t.states()) && zones.equals(zoneData.zones()), "Swap took over the wall's pixel: " + swap.line());
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void twoSwapsOverDecayedGroundReturnEveryCell(GameTestHelper helper) {
        inTown(helper, 46000, t -> {
            var floor = t.plan(A).at(0, 0, -1);
            t.check(t.hub.logo(A).orElseThrow().gate().grass().contains(floor), "Missing initial grass record");
            t.level.setBlockAndUpdate(floor, Blocks.DIRT.defaultBlockState());
            t.level.setBlockAndUpdate(t.plan(A).at(-1, 4, 2), Blocks.GLASS.defaultBlockState());
            var before = t.states();
            var first = t.swap();
            t.check(first.done(), "First swap refused: " + first.line());
            var second = t.swap();
            t.check(second.done() && before.equals(t.states()), "Could not undo the swap: " + second.line());
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void frontKeepsAnAlreadyCorrectLogoOnTheNextPass(GameTestHelper helper) {
        inTown(helper, 46400, t -> {
            t.apps.replaceAll(a -> a.id().equals(A) ? a.withSpot("N63L0", a.group()) : a);
            var saved = t.states();
            var front = TownMoves.front(t.level.getServer(), t.keeper, t.game());
            t.check(front.done(), front.line());
            t.pass();
            t.check(t.hub.logo(A).filter(logo -> logo.place().equals("N0L0")).isPresent()
                    && saved.equals(t.states()) && t.app(A).place().equals("N0L0"), "The ordinary pass undid front and removed the logo");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aRolledBackSwapKeepsTheRecoveryHistory(GameTestHelper helper) {
        inTown(helper, 46800, t -> {
            Files.createDirectories(t.snapshots);
            var originals = new ArrayList<Path>();
            for (int i = 0; i < 20; i++) {
                var file = t.snapshots.resolve(String.format(Locale.ROOT, "%019d-%s.dat", i, UUID.randomUUID()));
                var tag = new CompoundTag();
                tag.putInt("review_fixture", i);
                NbtIo.writeCompressed(tag, file);
                originals.add(file);
            }
            t.level.setBlockAndUpdate(t.plan(A).at(-1, 4, 2), Blocks.GLASS.defaultBlockState());
            var before = t.states();
            var records = t.hub.logos();
            var game = t.game();
            var failing = new TownMoves.Game(game.catalogue(), game.pictures(), game.read(), game.spots(),
                    (token, spots) -> { throw new IOException("Fixture apps file is read-only"); });
            var swap = TownMoves.swap(t.level.getServer(), t.keeper, failing, A, B);
            t.check(!swap.done() && before.equals(t.states()) && records.equals(t.hub.logos()), "Apps failure did not roll back");
            t.check(originals.stream().allMatch(Files::exists), "A refused command erased a previous recovery file");
            try (var files = Files.list(t.snapshots)) {
                t.check(files.count() == 21, "Rollback did not keep its recovery file");
            }
            var committed = t.swap();
            t.check(committed.done() && !committed.line().contains("save did not finish"), "Could not commit the next swap: " + committed.line());
            try (var files = Files.list(t.snapshots)) {
                t.check(files.count() == 20 && !Files.exists(originals.getFirst()), "A successful swap did not prune the oldest history");
            }
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void moveSkipsAStandingEntranceWhoseAppIsAbsent(GameTestHelper helper) {
        inTown(helper, 47800, t -> {
            var edit = t.plan(B).at(-1, 0, 0);
            t.level.setBlockAndUpdate(edit, Blocks.GLASS.defaultBlockState());
            t.apps.replaceAll(app -> app.id().equals(B) ? app.withAbsent(true) : app);
            var retained = t.hub.logo(B).orElseThrow();
            var destination = Place.parse("S0R0").orElseThrow();
            t.remember(Town.plan(t.hub, t.app(A), destination, PICTURE));
            var result = TownMoves.move(t.level.getServer(), t.keeper, t.game(), A, destination.group());
            t.check(result.done() && t.hub.logo(A).orElseThrow().place().equals(destination.name()), "Move stopped at the absent app: " + result.line());
            t.check(t.hub.logo(B).orElseThrow().equals(retained) && t.level.getBlockState(edit).is(Blocks.GLASS),
                    "Move changed the absent app's entrance");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void frontSkipsAVacantPlaceBlockedAboveTheShortSign(GameTestHelper helper) {
        inTown(helper, 48200, t -> {
            var blocked = Place.parse("N0R0").orElseThrow();
            var next = Place.parse("N1L0").orElseThrow();
            var shortSign = blocked.plan(PICTURE, t.level.dimension(), t.hub.home().pos(), "?", null).signSpace();
            var plan = Town.plan(t.hub, t.app(B), blocked, PICTURE);
            var obstacle = plan.signSpace().stream().filter(pos -> !shortSign.contains(pos)).findFirst().orElseThrow();
            t.original.put(obstacle, t.level.getBlockState(obstacle));
            t.level.setBlockAndUpdate(obstacle, Blocks.GLASS.defaultBlockState());
            t.remember(Town.plan(t.hub, t.app(B), next, PICTURE));
            // The first entrance stays where it stands, but its saved place is stale during this moving front.
            t.apps.replaceAll(app -> app.id().equals(B) ? app.withSpot(app.place(), blocked.group().key())
                    : app.withSpot("N63L0", app.group()));
            var result = TownMoves.front(t.level.getServer(), t.keeper, t.game());
            t.check(result.done() && t.hub.logo(B).orElseThrow().place().equals(next.name()),
                    "Front stopped at an obstructed sign: " + result.line());
            t.check(result.pass().lines().stream().anyMatch(line -> line.contains(blocked.name()) && line.contains("glass"))
                    && t.level.getBlockState(obstacle).is(Blocks.GLASS), "Front did not name and leave the sign obstruction");
            t.check(t.app(A).place().equals("N0L0") && t.app(B).place().equals(next.name()), "Front did not save both assignments");
        });
    }

    private static final class TownFixture {
        final GameTestHelper helper;
        final ServerLevel level;
        final HubData hub;
        final Path snapshots;
        final TownKeeper keeper = new TownKeeper();
        final List<AppDefinition> apps = new ArrayList<>();
        final List<Entity> originalSigns = new ArrayList<>();
        final Map<BlockPos, BlockState> original = new HashMap<>();

        TownFixture(GameTestHelper helper, HubData hub, Path snapshots) {
            this.helper = helper;
            this.level = helper.getLevel();
            this.hub = hub;
            this.snapshots = snapshots;
        }

        void check(boolean ok, String message) { helper.assertTrue(ok, message); }

        void build(String id, String site) throws IOException {
            var place = Place.parse(site).orElseThrow();
            String name = id.equals(B) ? "Second entrance with a long sign" : "First entrance";
            var app = new AppDefinition(id, name, List.of(id), "minecraft:ender_pearl", true).withSpot(site, place.group().key());
            apps.add(app);
            remember(plan(id));
            Town.build(level.getServer(), app, place, PICTURE);
            originalSigns.add(sign(id));
        }

        void remember(GatePlan plan) {
            for (var pos : plan.entranceCells()) original.putIfAbsent(pos, level.getBlockState(pos));
            for (var pos : plan.floor()) original.putIfAbsent(pos, level.getBlockState(pos));
        }

        AppDefinition app(String id) { return apps.stream().filter(a -> a.id().equals(id)).findFirst().orElseThrow(); }

        GatePlan plan(String id) {
            var app = app(id);
            return Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), PICTURE);
        }

        Entity sign(String id) {
            return level.getEntity(hub.logo(id).orElseThrow().gate().sign().orElseThrow());
        }

        Map<BlockPos, BlockState> states() {
            var result = new HashMap<BlockPos, BlockState>();
            original.keySet().forEach(pos -> result.put(pos, level.getBlockState(pos)));
            return result;
        }

        void save(Map<String, AppsConfig.Spot> spots) {
            apps.replaceAll(a -> spots.containsKey(a.id()) ? a.withSpot(spots.get(a.id()).place(), spots.get(a.id()).group()) : a);
        }

        TownMoves.Game game() {
            return new TownMoves.Game(() -> new TownMoves.Snapshot(apps, new TownKeeper.Programs(List.copyOf(apps), true)),
                    a -> Optional.of(PICTURE), a -> {}, this::save, (token, spots) -> { save(spots); return true; });
        }

        void pass() { keeper.keep(level.getServer(), game().programs(), game().pictures(), this::save); }
        TownMoves.Said swap() { return TownMoves.swap(level.getServer(), keeper, game(), A, B); }

        void cleanup() {
            originalSigns.forEach(Entity::discard);
            for (var logo : hub.logos()) {
                logo.gate().sign().map(level::getEntity).ifPresent(Entity::discard);
                hub.remove(logo.app());
            }
            ZoneData.get(level.getServer()).remove(z -> List.of(A, B, WALL).contains(z.app()));
            original.forEach((pos, state) -> level.setBlock(pos, state, 2));
            // The fixture starts without paving. FlatHub.pave here replaces only open grass.
            for (var block : hub.fixed().blocks()) level.setBlock(block.pos(), Blocks.GRASS_BLOCK.defaultBlockState(), 2);
        }
    }

    private interface Body { void run(TownFixture t) throws IOException; }

    private static void inTown(GameTestHelper helper, int offset, Body body) {
        var level = helper.getLevel();
        var column = helper.absolutePos(BlockPos.ZERO).offset(offset, 0, 0);
        var chunks = ChunkWaits.chunks(column.offset(-32, 0, -48), column.offset(32, 0, 35));
        ChunkWaits.hold(level, chunks, true);
        helper.startSequence().thenWaitUntil(ChunkWaits.waitFor(helper, level, chunks, () -> ChunkWaits.loaded(level, chunks),
                "Review town chunks did not load", () -> {})).thenExecute(() -> {
            var server = level.getServer();
            var previous = HubData.get(server);
            boolean enabled = DesktopWorld.isEnabled(server);
            var home = column.atY(level.getHeight(Heightmap.Types.WORLD_SURFACE, column.getX(), column.getZ()));
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home),
                    new HubData.Fixed(List.of(), List.of()));
            var dir = TownSeal.file(server.getWorldPath(LevelResource.ROOT)).resolveSibling("entrance-snapshots");
            var aside = dir.resolveSibling("review-history-" + UUID.randomUUID());
            var fixture = new TownFixture(helper, hub, dir);
            try {
                boolean hadHistory = Files.exists(dir);
                if (hadHistory) Files.move(dir, aside);
                try {
                    DesktopWorld.setEnabled(server, true);
                    HubData.store(server, hub);
                    fixture.check(hub.refusal().isEmpty() && hub.logos().isEmpty(), "Use a fresh game-test town for this fixture");
                    try {
                        fixture.build(A, "N0L0");
                        fixture.build(B, "S0L0");
                        body.run(fixture);
                    } finally {
                        fixture.cleanup();
                    }
                } finally {
                    if (Files.isDirectory(dir)) {
                        try (var files = Files.list(dir)) {
                            for (var file : files.toList()) Files.delete(file);
                        }
                        Files.delete(dir);
                    }
                    if (hadHistory) Files.move(aside, dir);
                    DesktopWorld.setEnabled(server, enabled);
                    if (previous != null) HubData.store(server, previous);
                    server.saveEverything(true, true, true);
                }
            } catch (IOException error) {
                helper.assertTrue(false, "Could not run command fixture: " + error);
            } finally {
                ChunkWaits.hold(level, chunks, false);
            }
        }).thenSucceed();
    }
}

package dev.aresos.test;

import dev.aresos.catalogue.AppGroup;
import dev.aresos.config.AppDefinition;
import dev.aresos.hub.HubData;
import dev.aresos.hub.HubLayout;
import dev.aresos.hub.Place;
import dev.aresos.hub.Town;
import dev.aresos.hub.TownKeeper;
import dev.aresos.hub.TownSeal;
import dev.aresos.world.DesktopWorld;
import dev.aresos.world.HomeSites;
import dev.aresos.zone.AppZone;
import dev.aresos.zone.GateBuilder;
import dev.aresos.zone.GatePicture;
import dev.aresos.zone.GatePlan;
import dev.aresos.zone.Placing;
import dev.aresos.zone.ZoneData;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.gametest.v1.GameTest;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.level.storage.SavedDataStorage;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

import java.io.IOException;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Consumer;

public final class ReviewGameTests {
    private static final String BATCH = "aresos-test:entrance_safety";
    private static final int TIMEOUT = ChunkWaits.LOAD_TICKS + 1000;
    private static final Place PLACE = Place.parse("N0R0").orElseThrow();
    private static final GatePicture BLUE = GatePicture.plain("blue_concrete", HubLayout.SIZE);
    private static final GatePicture RED = GatePicture.plain("red_concrete", HubLayout.SIZE);

    private static Consumer<MinecraftServer> onSave = server -> {};
    static {
        ServerLifecycleEvents.BEFORE_SAVE.register((server, flush, force) -> {
            if (flush && force) onSave.accept(server);
        });
    }

    private static GatePicture openPicture() {
        var pixels = new String[HubLayout.SIZE * HubLayout.SIZE];
        pixels[11] = "blue_concrete";
        return GatePicture.ofBlocks(pixels, HubLayout.SIZE);
    }

    private record Site(GameTestHelper helper, ServerLevel level, HubData hub, AppDefinition app, GatePlan plan) {
        void check(boolean passed, String reason) { helper.assertTrue(passed, reason); }

        TownKeeper.Pass pass(GatePicture picture) {
            return pass(new TownKeeper(), picture, List.of(app));
        }

        TownKeeper.Pass pass(TownKeeper keeper, GatePicture picture, List<AppDefinition> apps) {
            return keeper.keep(level.getServer(), new TownKeeper.Programs(apps, true),
                    ignored -> Optional.of(picture), spots -> {});
        }

        HubData.Logo logo() { return hub.logo(app.id()).orElseThrow(); }

        void zone(BlockPos trigger, BlockPos exit, List<BlockPos> blocks) {
            var point = Vec3.atBottomCenterOf(exit);
            check(HomeSites.isSafe(level, point), "Fixture needs a safe return point");
            ZoneData.get(level.getServer()).add(new AppZone(UUID.randomUUID().toString(), app.id() + "-other",
                    level.dimension(), trigger, trigger, AppZone.exit(level.dimension(), point, new AABB(trigger)), blocks));
        }
    }

    @FunctionalInterface
    private interface Scenario { void run(Site site) throws IOException; }

    private static BlockState block(String id) { return Placing.state("minecraft:" + id); }

    private static void inTown(GameTestHelper helper, int offset, GatePicture old, Scenario scenario) {
        inTown(helper, offset, old, false, scenario);
    }

    private static void inTown(GameTestHelper helper, int offset, GatePicture old, boolean omitMat, Scenario scenario) {
        var level = helper.getLevel();
        var column = helper.absolutePos(BlockPos.ZERO).east(offset);
        var chunks = ChunkWaits.chunks(column.offset(-32, 0, -40), column.offset(32, 0, 32));
        ChunkWaits.hold(level, chunks, true);
        helper.startSequence().thenWaitUntil(ChunkWaits.waitFor(helper, level, chunks, () -> ChunkWaits.loaded(level, chunks),
                "Review town chunks did not load", () -> {})).thenExecute(() -> {
            var server = level.getServer();
            var previous = HubData.get(server);
            boolean desktop = DesktopWorld.isEnabled(server);
            var home = column.atY(level.getHeight(Heightmap.Types.WORLD_SURFACE, column.getX(), column.getZ()));
            String id = "review-" + offset;
            var app = new AppDefinition(id, "Review", List.of(id), "minecraft:paper", false)
                    .withMine(true).withSpot(PLACE.name(), AppGroup.INTERNET.key());
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home),
                    new HubData.Fixed(List.of(), List.of()));
            var plan = Town.plan(hub, app, PLACE, old);
            var ground = new HashMap<BlockPos, BlockState>();
            var matObstruction = plan.at(-3, 5, -1);
            ground.put(matObstruction, level.getBlockState(matObstruction));
            for (var pos : plan.entranceCells()) ground.put(pos, level.getBlockState(pos));
            for (var pos : plan.floor()) ground.put(pos, level.getBlockState(pos));
            try {
                DesktopWorld.setEnabled(server, true);
                HubData.store(server, hub);
                if (omitMat) {
                    // The town accepts its own paving under a gate, but the mat requires grass or dirt around it.
                    level.setBlockAndUpdate(matObstruction, Blocks.STONE.defaultBlockState());
                    hub.pave(List.of(new HubData.Placed(matObstruction, "minecraft:stone")));
                }
                Town.build(server, app, PLACE, old);
                scenario.run(new Site(helper, level, hub, app, plan));
            } catch (IOException error) {
                helper.assertTrue(false, "Could not run review fixture: " + error.getMessage());
            } finally {
                hub.remove(id).flatMap(logo -> logo.gate().sign()).map(level::getEntity).ifPresent(Entity::discard);
                ZoneData.get(server).remove(zone -> zone.app().equals(id) || zone.app().equals(id + "-other"));
                ground.forEach(level::setBlockAndUpdate);
                if (previous != null) HubData.store(server, previous);
                DesktopWorld.setEnabled(server, desktop);
                ChunkWaits.hold(level, chunks, false);
                // Failed assertions may end the runner without its last save.
                if (offset == 46200) server.saveEverything(true, true, true);
            }
        }).thenSucceed();
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aRedrawCannotBuryAnotherWorkingTrigger(GameTestHelper helper) {
        inTown(helper, 45000, openPicture(), site -> {
            var trigger = site.plan.at(1, 1, 0);
            site.check(HomeSites.isSafe(site.level, Vec3.atBottomCenterOf(trigger)), "Fixture trigger is obstructed");
            site.zone(trigger, site.hub.home().pos(), List.of());
            var keeper = new TownKeeper();
            var first = site.pass(keeper, RED, List.of(site.app));
            site.check(HomeSites.isSafe(site.level, Vec3.atBottomCenterOf(trigger)), "The redraw buried the other app's one-cell doorway");
            site.check(site.logo().picture().equals(openPicture().hash()) && first.pending()
                    && first.lines().size() == 1 && first.lines().getFirst().contains(site.app.id() + "-other"),
                    "A trigger refusal should keep the old picture and name the other app once");
            site.check(site.pass(keeper, RED, List.of(site.app)).lines().isEmpty(), "Repeated the trigger refusal");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aRedrawCannotRemoveTheFloorBelowAnotherExit(GameTestHelper helper) {
        inTown(helper, 45200, BLUE, site -> {
            var exit = site.plan.at(1, 1, 12);
            site.zone(site.hub.home().pos(), exit, List.of());
            site.pass(openPicture());
            site.check(HomeSites.isSafe(site.level, Vec3.atBottomCenterOf(exit)), "The redraw removed another doorway's return platform");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aMatchingPixelBelongingToAManualLogoStaysWithIt(GameTestHelper helper) {
        inTown(helper, 45400, openPicture(), site -> {
            // Records and material left by a one-pixel /aresos logo wall facing north at the edge of this open picture.
            var pixel = site.plan.at(0, 0, 0);
            var near = pixel.south();
            var far = pixel.south(2);
            var exit = pixel.south(4);
            var manual = new AppZone(UUID.randomUUID().toString(), site.app.id() + "-other", site.level.dimension(),
                    near, far, AppZone.exit(site.level.dimension(), Vec3.atBottomCenterOf(exit),
                    new AABB(near).minmax(new AABB(far))), List.of(pixel));
            ZoneData.get(site.level.getServer()).add(manual);
            site.level.setBlockAndUpdate(pixel, block("red_concrete"));
            site.pass(RED);
            site.check(!site.hub.holds(site.level, pixel), "Matching artwork took ownership of another logo's pixel");
            site.pass(BLUE);
            site.check(site.logo().picture().equals(BLUE.hash()), "Redraw refused instead of drawing around the manual pixel");
            site.check(site.level.getBlockState(pixel).is(block("red_concrete").getBlock()), "The second redraw repainted the manual logo");
            site.check(!site.hub.holds(site.level, pixel), "Both logos own the same pixel");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void aHandBuiltGateCannotFillAnotherEntrancesMinedEdge(GameTestHelper helper) {
        inTown(helper, 46400, openPicture(), site -> {
            // Only the bottom pixel of the last column was painted. Mine it through all three layers.
            var corner = site.plan.at(0, 11, 0);
            for (int d = 0; d < HubLayout.DEPTH; d++) {
                var pos = site.plan.at(d, 11, 0);
                site.check(site.level.getBlockState(pos).is(block("blue_concrete").getBlock()), "Fixture edge is missing");
                site.level.setBlockAndUpdate(pos, Blocks.AIR.defaultBlockState());
            }
            site.check(site.logo().his().orElseThrow().contains(corner), "The mined corner was not recorded");
            var manual = GatePlan.of(RED, site.level.dimension(), corner, site.plan.outward(), "Second", null, "red_concrete");
            AppZone built = null;
            try {
                built = GateBuilder.build(site.level, site.app.id() + "-other", manual);
            } catch (IOException refusal) {
                site.check(site.level.getBlockState(corner).isAir() && refusal.getMessage().contains("edited entrance"),
                        "The mined corner was not the reason for the refusal: " + refusal.getMessage());
                return;
            }
            try {
                site.check(site.level.getBlockState(corner).isAir(), "The hand-built gate wrote red concrete into the owner's mined corner");
            } finally {
                try {
                    GateBuilder.remove(site.level.getServer(), built);
                } catch (IOException error) {
                    site.check(false, "Could not clean up the hand-built gate: " + error.getMessage());
                }
            }
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void removingATemporaryBlockDoesNotReserveAnEmptyPixel(GameTestHelper helper) {
        inTown(helper, 46000, openPicture(), site -> {
            var cell = site.plan.at(1, 0, 5);
            var keeper = new TownKeeper();
            site.level.setBlockAndUpdate(cell, Blocks.GLASS.defaultBlockState());
            site.pass(keeper, openPicture(), List.of(site.app.withAbsent(true)));
            site.check(site.hub.logo(site.app.id()).isPresent(), "The occupied cell did not reserve the entrance");
            site.level.setBlockAndUpdate(cell, Blocks.AIR.defaultBlockState());
            site.pass(keeper, RED, List.of(site.app));
            site.check(site.logo().picture().equals(RED.hash()), "Redraw was refused");
            site.check(site.level.getBlockState(cell).is(block("red_concrete").getBlock()) && site.hub.holds(site.level, cell),
                    "The mod kept a hole where a temporary block was removed before the new picture arrived");
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void oneFlushedSaveCoversAllRedrawsInThePass(GameTestHelper helper) {
        inTown(helper, 46200, BLUE, site -> {
            var server = site.level.getServer();
            var otherPlace = Place.parse("N0L0").orElseThrow();
            var other = new AppDefinition(site.app.id() + "-second", "Second", List.of("second"), "minecraft:paper", false)
                    .withMine(true).withSpot(otherPlace.name(), AppGroup.INTERNET.key());
            Town.build(server, other, otherPlace, BLUE);
            try {
                var passes = new int[1];
                var keeper = new TownKeeper();
                onSave = saving -> {
                    site.check(saving == server, "Unexpected server saved during redraw");
                    site.check(site.logo().picture().equals(RED.hash()) && site.hub.logo(other.id()).orElseThrow().picture().equals(RED.hash()),
                            "The world was flushed before both redraw records were ready");
                    passes[0]++;
                };
                var apps = List.of(site.app, other);
                site.pass(keeper, RED, apps);
                site.check(passes[0] == 1, "Expected one complete flushed save for two redraws, got " + passes[0]);
                var world = server.getWorldPath(LevelResource.ROOT);
                var storage = new SavedDataStorage(world.resolve(LevelResource.DATA.id()), server.getFixerUpper(), server.registryAccess());
                var reopened = HubData.open(storage, world, TownSeal.seed(server));
                site.check(reopened != null && !reopened.frozen() && reopened.logos().equals(site.hub.logos()),
                        "The completed redraw pass did not save its sealed records");
                site.pass(keeper, RED, apps);
                site.check(passes[0] == 1, "An unchanged pass flushed the world again");
            } finally {
                onSave = saving -> {};
                Town.remove(server, other.id());
            }
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void anUnchangedUnloadedLogoDoesNotKeepTheTownPending(GameTestHelper helper) {
        inTown(helper, 46800, BLUE, site -> {
            var place = Place.parse("N12R12").orElseThrow();
            var far = new AppDefinition(site.app.id() + "-far", "Far", List.of("far"), "minecraft:paper", false)
                    .withMine(true).withSpot(place.name(), AppGroup.INTERNET.key());
            var plan = Town.plan(site.hub, far, place, BLUE);
            site.check(!GateBuilder.loaded(site.level, plan.entranceCells()), "Fixture far entrance is loaded");
            // Stand in for a saved logo and its already paved road, with the far chunks still on disk.
            var zone = UUID.randomUUID().toString();
            site.hub.add(new HubData.Logo(far.id(), place.name(), BLUE.hash(), GatePicture.CONVERTER, far.name(), Optional.empty(),
                    zone, new AppZone.Gate(List.of(), List.of(), Optional.empty()), Optional.of(List.of())));
            var end = place.group().block(site.hub.home().pos(), HubLayout.avenueEnd(place.row()), 0, -1);
            site.hub.pave(List.of(new HubData.Placed(end, "minecraft:light_blue_concrete")));
            try {
                var pass = site.pass(new TownKeeper(), BLUE, List.of(site.app, far));
                site.check(!pass.pending() && pass.lines().isEmpty() && site.hub.logo(far.id()).isPresent(),
                        "An unchanged unloaded logo kept the town pending: " + pass);
            } finally {
                site.hub.remove(far.id());
                ZoneData.get(site.level.getServer()).remove(saved -> saved.id().equals(zone));
            }
        });
    }

    @GameTest(environment = BATCH, maxTicks = TIMEOUT)
    public void ordinaryGroundInAnUnlaidMatDoesNotReserveTheEntrance(GameTestHelper helper) {
        inTown(helper, 47000, BLUE, true, site -> {
            site.check(site.logo().gate().ground().isEmpty(), "Fixture should omit the mat");
            var keeper = new TownKeeper();
            site.pass(keeper, RED, List.of(site.app));
            site.check(site.logo().picture().equals(RED.hash()), "Redraw was refused");
            for (var pos : site.plan.doormat())
                site.check(site.level.getBlockState(pos).is(Blocks.GRASS_BLOCK), "Redrawing the gate changed ordinary ground");
            site.pass(keeper, RED, List.of(site.app.withAbsent(true)));
            site.check(site.hub.logo(site.app.id()).isEmpty(), "The ordinary ground of an unlaid mat kept an unedited entrance");
            for (var pos : site.plan.doormat())
                site.check(site.level.getBlockState(pos).is(Blocks.GRASS_BLOCK), "Taking down the gate changed ordinary ground");
        });
    }
}

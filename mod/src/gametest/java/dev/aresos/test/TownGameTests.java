package dev.aresos.test;

import dev.aresos.catalogue.AppGroup;
import dev.aresos.config.AppDefinition;
import dev.aresos.config.AppsConfig;
import dev.aresos.hub.FlatHub;
import dev.aresos.hub.HubData;
import dev.aresos.hub.HubLayout;
import dev.aresos.hub.Place;
import dev.aresos.hub.Town;
import dev.aresos.hub.TownKeeper;
import dev.aresos.hub.TownMoves;
import dev.aresos.hub.TownSeal;
import dev.aresos.world.DesktopWorld;
import dev.aresos.world.NetherHome;
import dev.aresos.zone.AppZone;
import dev.aresos.zone.Entrance;
import dev.aresos.zone.GateBuilder;
import dev.aresos.zone.GatePicture;
import dev.aresos.zone.GatePlan;
import dev.aresos.zone.Placing;
import dev.aresos.zone.ZoneData;
import net.fabricmc.fabric.api.gametest.v1.GameTest;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.GlobalPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.NbtUtils;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import dev.aresos.mixin.TextDisplayAccess;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.network.chat.Component;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.entity.Display;
import net.minecraft.world.entity.decoration.ArmorStand;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.WallTorchBlock;
import net.minecraft.world.level.block.WallSignBlock;
import net.minecraft.world.level.block.entity.ChestBlockEntity;
import net.minecraft.world.level.block.entity.SignBlockEntity;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LightBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.level.storage.LevelStorageSource;
import net.minecraft.world.level.storage.SavedDataStorage;

import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;

import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalLong;
import java.util.Set;

import static dev.aresos.test.ChunkWaits.LOAD_TICKS;
import static dev.aresos.test.ChunkWaits.chunks;
import static dev.aresos.test.ChunkWaits.hold;
import static dev.aresos.test.ChunkWaits.loaded;
import static dev.aresos.test.ChunkWaits.waitFor;

/**
 * Package 36: the town's record in hub.dat and the one function every block of the hub goes through. The town test
 * is alone in its batch, because the hub's record is one per server; it builds its flat home far from every plot,
 * on new ground in every run, as the flat-home tests do, and holds the chunks it needs with a ticket of its own.
 */
public final class TownGameTests {
    private static final String BATCH = "aresos-test:town";
    /**
     * The framework's own bound, never reached while the server ticks (package 39b, as package 37's): every wait fails
     * by itself and releases the test's tickets after {@link ChunkWaits#LOAD_TICKS} ticks or
     * {@link ChunkWaits#WAIT_NANOS} on the wall clock, a test waits at most twice, and its other steps take a few ticks.
     * On 2026-11-14 the seal test failed once waiting 400,000 ticks for its chunks, a few seconds on a busy laptop.
     */
    private static final int MAX_TICKS = 2 * LOAD_TICKS + 1_000;

    private static void check(boolean condition, String message) { if (!condition) throw new AssertionError(message); }

    private static BlockState block(String name) {
        return BuiltInRegistries.BLOCK.getValue(Identifier.withDefaultNamespace(name)).defaultBlockState();
    }

    /** A drawn icon: a white ring on a dark blue plate. Nothing of a real app. */
    private static GatePicture picture() { return picture(0xff2d2f8f); }

    /** A white ring on a plate of this colour. */
    private static GatePicture picture(int plate) {
        var icon = new BufferedImage(96, 96, BufferedImage.TYPE_INT_ARGB);
        for (int y = 0; y < 96; y++) for (int x = 0; x < 96; x++) {
            double r = Math.hypot(x - 47.5, y - 47.5);
            icon.setRGB(x, y, r > 18 && r < 32 ? 0xffffffff : plate);
        }
        return GatePicture.of(icon, HubLayout.SIZE);
    }

    /**
     * The ground a town test holds around its home column, in blocks from it: the pad, the four roads out to their
     * names, and the front rows of the north and west groups. Package 36b: it reached 16 blocks south, and the logo at
     * W0L0 with the ground its build looks at reaches 17. The run puts each test's plot anywhere, so in one run of
     * sixteen that ground lay in a chunk the test did not hold and so did not wait for; when that chunk was not loaded
     * yet, the pass that should have built Spotify's logo there said nothing and built nothing.
     */
    private static final BlockPos TOWN_FROM = new BlockPos(-48, 0, -60), TOWN_TO = new BlockPos(48, 0, 32);

    /** The chunks of the town's ground around this home column. */
    private static Set<Long> town(BlockPos column) { return chunks(column.offset(TOWN_FROM), column.offset(TOWN_TO)); }

    /**
     * How far around a logo's cells its build looks: the lights' surroundings, {@code GateBuilder.prepare}'s own number
     * (package 39b; it was a copy). The solid blocks' and the doormat's surroundings are 2.
     */
    private static final int LOOKS = GateBuilder.LIGHT_MELTS;

    /**
     * Checks that a logo in each of these places, with the ground its build looks at, lies inside the town's ground
     * ({@link #town}). It holds or fails in every run alike; the chunks themselves would show a place reaching past
     * that ground only in the runs whose plot puts it across a chunk border. Returns the places, for {@link #allListed}.
     */
    private static Set<String> withinTown(HubData hub, AppDefinition app, GatePicture picture, String... places) {
        var home = hub.home().pos();
        for (var name : places) {
            var plan = Town.plan(hub, app, Place.parse(name).orElseThrow(), picture);
            var cells = new ArrayList<BlockPos>(plan.space());
            cells.addAll(plan.signSpace());
            cells.addAll(plan.walkway());
            cells.addAll(plan.doormatSurround());
            cells.addAll(plan.floor());
            cells.addAll(plan.blocks().keySet());
            cells.addAll(plan.doormat());
            cells.addAll(plan.lights());
            for (var cell : cells) {
                var at = cell.subtract(home);
                check(at.getX() - LOOKS >= TOWN_FROM.getX() && at.getX() + LOOKS <= TOWN_TO.getX()
                                && at.getZ() - LOOKS >= TOWN_FROM.getZ() && at.getZ() + LOOKS <= TOWN_TO.getZ(),
                        "Fixture: the logo at " + name + " reaches past the ground the test holds, at " + at.toShortString() + " from home");
            }
        }
        return new java.util.TreeSet<>(List.of(places));
    }

    /**
     * At the end of a town test that uses {@link #withinTown} (36b's review, NIT 2): every place a logo of the test
     * stood in was on its list, so a step that builds somewhere else cannot reach past the held ground unnoticed.
     */
    private static void allListed(Set<String> stood, Set<String> listed) {
        var off = new java.util.TreeSet<>(stood);
        off.removeAll(listed);
        check(off.isEmpty(), "Fixture: logos stood at " + off + ", which withinTown did not check (it checked " + listed + ")");
    }

    private static Map<BlockPos, BlockState> snapshot(ServerLevel level, BlockPos from, BlockPos to) {
        var states = new HashMap<BlockPos, BlockState>();
        for (var pos : BlockPos.betweenClosed(from, to)) states.put(pos.immutable(), level.getBlockState(pos));
        return states;
    }

    private interface Body { void run(ServerLevel level, BlockPos home) throws IOException; }

    /** Runs the body around a home block of its own once the ground there is loaded, and puts back the server's hub record. */
    private static void inTown(GameTestHelper helper, int offset, Body body) {
        inTown(helper, offset, TOWN_FROM, TOWN_TO, false, body);
    }

    private static void inTown(GameTestHelper helper, int offset, BlockPos from, BlockPos to, boolean resetArrival, Body body) {
        var level = helper.getLevel();
        var server = level.getServer();
        BlockPos column = helper.absolutePos(BlockPos.ZERO).offset(offset, 0, 0);
        var chunks = chunks(column.offset(from), column.offset(to));
        hold(level, chunks, true);
        helper.startSequence().thenWaitUntil(waitFor(helper, level, chunks, () -> loaded(level, chunks), "The town's chunks are not loaded yet", () -> { })).thenExecute(() -> {
            var previous = HubData.get(server);
            boolean desktop = DesktopWorld.isEnabled(server);
            try {
                // The arrival fixture may hold an old gate at its new home column. Its far corner is beyond every
                // gate it builds, so use that grass surface before resetting its own ground.
                var surface = resetArrival ? column.offset(to.getX(), 0, to.getZ()) : column;
                BlockPos home = new BlockPos(column.getX(), level.getHeight(Heightmap.Types.WORLD_SURFACE, surface.getX(), surface.getZ()), column.getZ());
                if (resetArrival) resetArrivalFixture(level, home);
                check(level.getBlockState(home.below()).is(Blocks.GRASS_BLOCK) && level.getBlockState(home).isAir(), "Fixture: no grass surface at " + home);
                DesktopWorld.setEnabled(server, true);
                body.run(level, home);
            } catch (AssertionError error) {
                helper.assertTrue(false, error.getMessage());
            } catch (IOException error) {
                throw new AssertionError(error.getMessage(), error);
            } finally {
                DesktopWorld.setEnabled(server, desktop);
                if (previous != null) HubData.store(server, previous);
                hold(level, chunks, false);
            }
        }).thenSucceed();
    }

    @GameTest(environment = BATCH, maxTicks = MAX_TICKS)
    public void aTownLogoIsBuiltRecordedAndTakenDownThroughTheOneFunction(GameTestHelper helper) {
        inTown(helper, 15000, (level, home) -> {
            var server = level.getServer();
            var fixed = FlatHub.build(level, home);
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), fixed);
            HubData.store(server, hub);
            var discord = new AppDefinition("town-discord", "Discord", List.of("discord"), "minecraft:ender_pearl", false).withNames(List.of("towndc"));
            var picture = twoColours();
            var place = Place.parse("N0R0").orElseThrow();
            var listed = withinTown(hub, discord, picture, "N0R0", "N0L0", "N1L0");
            var plan = Town.plan(hub, discord, place, picture);
            BlockPos from = home.offset(-20, -2, -40), to = home.offset(20, 16, 2);
            var before = snapshot(level, from, to);

            Town.check(server, discord, place, picture);
            var logo = Town.build(server, discord, place, picture);

            // The world holds the plan: the logo, its niche back, the two lights and the mat.
            var expected = new HashMap<BlockPos, BlockState>();
            plan.blocks().forEach((pos, name) -> expected.put(pos, block(name)));
            plan.lights().forEach(pos -> expected.put(pos, Blocks.LIGHT.defaultBlockState().setValue(LightBlock.LEVEL, 15)));
            plan.doormatBlocks().forEach((pos, name) -> expected.put(pos, block(name)));
            expected.forEach((pos, state) -> check(level.getBlockState(pos).is(state.getBlock()), "At " + pos.subtract(home) + ": " + level.getBlockState(pos)));
            checkMat(level, plan, "orange_concrete", "cyan_concrete");
            check(level.getBlockState(plan.at(2, 5, 0)).equals(block("orange_wool"))
                    && level.getBlockState(plan.at(2, 6, 0)).equals(block("cyan_concrete")), "The first build lost the picture's back colours");
            check(plan.origin().equals(home.offset(4, 0, -20)), "N0R0 does not start where HUB.md 3.2 puts it: " + plan.origin().subtract(home));

            // hub.dat: app, place, picture, sign and zone, and every block placed with the ground the doormat replaced.
            check(logo.app().equals("town-discord") && logo.place().equals("N0R0") && logo.picture().equals(picture.hash())
                    && logo.converter() == GatePicture.CONVERTER && logo.name().equals("Discord") && logo.shortName().equals(Optional.of("towndc")),
                    "The logo's record: " + logo);
            var gate = logo.gate();
            var recorded = new HashMap<BlockPos, String>();
            gate.placed().forEach(placed -> recorded.put(placed.pos(), placed.block()));
            check(recorded.size() == expected.size() && gate.placed().size() == expected.size(), "Recorded " + recorded.size() + " blocks, placed " + expected.size());
            expected.forEach((pos, state) -> check(Placing.id(state).equals(recorded.get(pos)), "Record at " + pos.subtract(home) + ": " + recorded.get(pos)));
            check(gate.ground().size() == 8 && gate.ground().stream().allMatch(ground -> ground.block().equals("minecraft:grass_block")
                    && plan.doormat().contains(ground.pos())), "The doormat's ground: " + gate.ground());
            check(Set.copyOf(gate.grass()).equals(Set.copyOf(plan.floor())), "The grass it stands on: " + gate.grass().size());
            var sign = level.getEntity(gate.sign().orElseThrow());
            check(sign instanceof Display.TextDisplay && sign.position().equals(plan.sign().position()), "The sign: " + sign);
            check(HubData.get(server) == hub && hub.logo("town-discord").equals(Optional.of(logo)) && hub.logos().equals(List.of(logo)), "Not in the server's record");
            check(hub.blocks(level.dimension()).keySet().containsAll(recorded.keySet()) && hub.signs().contains(sign.getUUID()), "The record does not own the logo");
            var corner = plan.at(0, 0, 11);
            check(hub.logoAt(level, corner).equals(Optional.of(logo)) && hub.logoAt(level, home.below()).isEmpty(), "logoAt does not find the logo's block");
            check(hub.holds(level, corner) && hub.fixed().blocks().size() == fixed.blocks().size(), "The pad's record changed");
            // hub.dat written again in package 32's shape (as an older mod does) loses nothing: the logos are in town.dat.
            var hubDat = (net.minecraft.nbt.CompoundTag)HubData.CODEC.encodeStart(NbtOps.INSTANCE, hub).getOrThrow();
            check(!hubDat.contains("logos"), "hub.dat holds the logos: " + hubDat.keySet());
            var rewritten = HubData.CODEC.parse(NbtOps.INSTANCE, hubDat).getOrThrow();
            HubData.store(server, rewritten);
            check(HubData.get(server) == rewritten && rewritten.logos().equals(hub.logos()) && rewritten.holds(level, corner)
                    && rewritten.signs().equals(hub.signs()), "The logo did not survive hub.dat being written again");
            HubData.store(server, hub);

            // zones.dat: the trigger zone and exit, no gate and no blocks of its own; it is the town's and nothing else is.
            var zones = ZoneData.get(server).zones().stream().filter(zone -> zone.app().equals("town-discord")).toList();
            check(zones.size() == 1 && zones.getFirst().id().equals(logo.zone()), "zones: " + zones);
            var zone = zones.getFirst();
            check(zone.min().equals(plan.nicheMin()) && zone.max().equals(plan.nicheMax()) && zone.exit().equals(plan.exit())
                    && zone.blocks().isEmpty() && !zone.isGate(), "The town's zone: " + zone);
            check(HubData.town(server, zone), "The zone is not the town's");
            var his = new AppZone("his-own", "town-discord", zone.dimension(), zone.min(), zone.max(), zone.exit(), List.of());
            check(!HubData.town(server, his), "A zone of his counts as the town's");

            // Refusals change nothing: the same app twice, and another app in a place that is taken.
            var built = snapshot(level, from, to);
            refused(() -> Town.build(server, discord, place, picture), "already stands");
            var chrome = new AppDefinition("town-chrome", "Chrome", List.of("chrome"), "minecraft:ender_pearl", false);
            refused(() -> Town.build(server, chrome, place, picture), "isn't clear");
            check(snapshot(level, from, to).equals(built) && hub.logos().equals(List.of(logo)), "A refused build changed something");

            // A blocked place: something of his in the logo's box, or a floor that isn't grass under the way in.
            var n0l0 = Place.parse("N0L0").orElseThrow();
            BlockPos hisBlock = home.offset(-10, 3, -21);
            level.setBlockAndUpdate(hisBlock, Blocks.OAK_PLANKS.defaultBlockState());
            var clear = refused(() -> Town.check(server, chrome, n0l0, picture), "isn't clear");
            check(!(clear instanceof GateBuilder.NotLoaded), "A blocked place reads as not loaded");
            level.setBlockAndUpdate(hisBlock, Blocks.AIR.defaultBlockState());
            Town.check(server, chrome, n0l0, picture);
            var n1l0 = Place.parse("N1L0").orElseThrow();
            BlockPos hisFloor = home.offset(-10, -1, -30);
            level.setBlockAndUpdate(hisFloor, Blocks.STONE.defaultBlockState());
            refused(() -> Town.check(server, chrome, n1l0, picture), "isn't untouched grass");
            level.setBlockAndUpdate(hisFloor, Blocks.GRASS_BLOCK.defaultBlockState());
            Town.check(server, chrome, n1l0, picture);

            // He changes one of its blocks in Build mode: from then on it is his, and the record lets go of it.
            level.setBlockAndUpdate(corner, Blocks.DIAMOND_BLOCK.defaultBlockState());
            check(!hub.holds(level, corner), "A block he changed is still the mod's");
            var left = hub.logo("town-discord").orElseThrow().gate().placed();
            check(left.size() == expected.size() - 1 && left.stream().noneMatch(placed -> placed.pos().equals(corner)), "The record kept a block he changed");

            // The take-down itself also refuses an edited entrance, including callers outside the ordinary pass.
            var editedWorld = snapshot(level, from, to);
            refused(() -> Town.remove(server, discord.id()), "built on this entrance");
            check(snapshot(level, from, to).equals(editedWorld) && hub.logo(discord.id()).isPresent()
                    && !sign.isRemoved() && ZoneData.get(server).zones().contains(zone), "A refused take-down changed the entrance");
            level.setBlockAndUpdate(corner, expected.get(corner));
            new TownKeeper().rebuild(server, new TownKeeper.Programs(List.of(discord.withMine(true).withSpot(place.name(), place.group().key())), true),
                    app -> Optional.of(picture), spots -> {});
            check(hub.holds(level, corner), "Redraw did not reclaim the restored block");
            var removal = Town.remove(server, discord.id());
            check(removal.removed() == expected.size() && removal.kept() == 0, "Removal: " + removal);
            for (var cell : before.entrySet()) {
                check(level.getBlockState(cell.getKey()).equals(cell.getValue()), "After removal " + cell.getKey().subtract(home)
                        + " is " + level.getBlockState(cell.getKey()) + ", was " + cell.getValue());
            }
            check(sign.isRemoved() && ZoneData.get(server).zones().stream().noneMatch(other -> other.id().equals(logo.zone())), "The sign or the zone stayed");
            check(hub.logos().isEmpty() && !HubData.town(server, zone) && !hub.blocks(level.dimension()).containsKey(plan.at(1, 1, 1)), "The record stayed");
            refused(() -> Town.remove(server, "town-discord"), "No logo");
            level.setBlockAndUpdate(corner, Blocks.AIR.defaultBlockState());

            // Review fixes 1, step B, point 2: a sign or a zone is taken down only while it is what the town made. He
            // edits the sign's text: it is his and stays; the logo's blocks and its zone still come down.
            var signed = Town.build(server, discord, place, picture);
            var edited = (Display.TextDisplay)level.getEntity(signed.gate().sign().orElseThrow());
            ((TextDisplayAccess)edited).aresos$setText(Component.literal("Discord\n/mine"));
            var withHisSign = Town.remove(server, "town-discord");
            check(withHisSign.removed() == expected.size() && !edited.isRemoved() && hub.logos().isEmpty()
                    && ZoneData.get(server).zones().stream().noneMatch(other -> other.id().equals(signed.zone())),
                    "His edited sign: " + withHisSign + ", taken away " + edited.isRemoved());
            for (var pos : expected.keySet()) check(level.getBlockState(pos).equals(before.get(pos)), "Around his sign " + pos.subtract(home) + " is " + level.getBlockState(pos));
            edited.discard();

            // Reused IDs: a zone of hisDisplay took the logo's zone ID (its box, another app) and a text display of hisDisplay, higher
            // up, the sign's ID. Neither is the town's; both stay, and the logo's blocks come down.
            var reused = Town.build(server, discord, place, picture);
            var townZone = ZoneData.get(server).zones().stream().filter(other -> other.id().equals(reused.zone())).findFirst().orElseThrow();
            check(HubData.town(server, townZone), "The rebuilt logo's zone is not the town's");
            ZoneData.get(server).remove(other -> other.id().equals(reused.zone()));
            var hisZone = new AppZone(reused.zone(), "his-app", townZone.dimension(), townZone.min(), townZone.max(), townZone.exit(), List.of());
            ZoneData.get(server).add(hisZone);
            check(!HubData.town(server, hisZone), "A zone of his with the logo's zone ID counts as the town's");
            var signId = reused.gate().sign().orElseThrow();
            var townSign = level.getEntity(signId);
            townSign.discard();
            var hisDisplay = EntityType.create(EntityTypes.TEXT_DISPLAY, TagValueInput.create(ProblemReporter.DISCARDING, level.registryAccess(), new CompoundTag()),
                    level, EntitySpawnReason.COMMAND).orElseThrow();
            hisDisplay.setUUID(signId);
            hisDisplay.snapTo(townSign.getX(), townSign.getY() + 4, townSign.getZ(), 0, 0);
            check(level.addFreshEntity(hisDisplay) && level.getEntity(signId) == hisDisplay, "Fixture: his display with the sign's ID");
            var withHisIds = Town.remove(server, "town-discord");
            boolean stayed = !hisDisplay.isRemoved() && ZoneData.get(server).zones().contains(hisZone);
            ZoneData.get(server).remove(other -> other.equals(hisZone));
            hisDisplay.discard();
            check(stayed && withHisIds.removed() == expected.size() && hub.logos().isEmpty(), "His zone or display with the logo's IDs: " + withHisIds + ", stayed " + stayed);
            for (var pos : expected.keySet()) check(level.getBlockState(pos).equals(before.get(pos)), "With his IDs " + pos.subtract(home) + " is " + level.getBlockState(pos));
            allListed(new java.util.TreeSet<>(List.of(logo.place(), signed.place(), reused.place())), listed);
        });
    }

    /**
     * The rule of the one function, cell by cell: untouched ground (air, grass or dirt with air above) or the mod's own
     * recorded block that is still that block. Built in the test's own plot.
     */
    @GameTest(environment = "aresos-test:desktop")
    public void theOneFunctionChangesOnlyUntouchedGroundOrTheBlockItRecorded(GameTestHelper helper) {
        var level = helper.getLevel();
        BlockPos a = helper.absolutePos(new BlockPos(1, 2, 1)), b = a.east(2), c = b.east(2);
        for (var pos : List.of(a, b, c)) { level.setBlockAndUpdate(pos, Blocks.AIR.defaultBlockState()); level.setBlockAndUpdate(pos.above(), Blocks.AIR.defaultBlockState()); }
        var stone = Blocks.STONE.defaultBlockState();

        // Air, then grass and dirt with nothing on them, are untouched; the change says what stood there.
        check(Placing.set(level, a, null, stone).equals(Optional.of(new Placing.Change(a, "minecraft:stone", "minecraft:air"))), "Air was refused");
        level.setBlockAndUpdate(b, Blocks.GRASS_BLOCK.defaultBlockState());
        check(Placing.set(level, b, null, stone).map(Placing.Change::before).equals(Optional.of("minecraft:grass_block")), "Open grass was refused");
        level.setBlockAndUpdate(c, Blocks.DIRT.defaultBlockState());
        check(Placing.set(level, c, null, stone).isPresent(), "Open dirt was refused");
        // His: grass with something on it, and any other block.
        level.setBlockAndUpdate(b, Blocks.GRASS_BLOCK.defaultBlockState());
        level.setBlockAndUpdate(b.above(), Blocks.OAK_PLANKS.defaultBlockState());
        check(Placing.set(level, b, null, stone).isEmpty() && level.getBlockState(b).is(Blocks.GRASS_BLOCK), "Grass under his block was paved");
        level.setBlockAndUpdate(b.above(), Blocks.AIR.defaultBlockState());
        level.setBlockAndUpdate(b, Blocks.DIAMOND_BLOCK.defaultBlockState());
        check(Placing.set(level, b, null, stone).isEmpty() && level.getBlockState(b).is(Blocks.DIAMOND_BLOCK), "His block was replaced");

        // A recorded block is changed only while it is still that block.
        check(Placing.set(level, a, "minecraft:gold_block", Blocks.AIR.defaultBlockState()).isEmpty() && level.getBlockState(a).is(Blocks.STONE),
                "A block other than the recorded one was removed");
        check(Placing.set(level, a, "minecraft:stone", Blocks.AIR.defaultBlockState()).isPresent() && level.getBlockState(a).isAir(), "The recorded block was not removed");
        check(Placing.set(level, a, "minecraft:stone", stone).isEmpty() && level.getBlockState(a).isAir(), "A recorded block that is gone was put back");

        // A light is still the mod's only at full level and dry.
        var light = Blocks.LIGHT.defaultBlockState().setValue(LightBlock.LEVEL, 15);
        check(Placing.still(light, "minecraft:light") && !Placing.still(light.setValue(LightBlock.LEVEL, 3), "minecraft:light")
                && !Placing.still(light.setValue(LightBlock.WATERLOGGED, true), "minecraft:light") && !Placing.still(stone, "minecraft:light"), "The light rule");
        check(Placing.state("minecraft:no_such_block").isAir() && Placing.state("minecraft:gold_block").is(Blocks.GOLD_BLOCK), "Recorded IDs");
        for (var pos : List.of(a, b, c)) level.setBlockAndUpdate(pos, Blocks.AIR.defaultBlockState());
        helper.succeed();
    }

    private static final String KEEP_BATCH = "aresos-test:town_keep";

    /** One app of the fake program list, in a group of his choosing (the saved {@code group}), with one short name or none. */
    private static AppDefinition app(String id, String name, String shortName, AppGroup group, boolean pinned, boolean mine) {
        return new AppDefinition(id, name, List.of(id), "minecraft:ender_pearl", pinned).withMine(mine)
                .withNames(shortName == null ? List.of() : List.of(shortName)).withSpot(null, group.key());
    }

    /** The keeping test's world outside the town: the fake apps file, the drawn pictures, what was saved. */
    private static final class Fake {
        final List<AppDefinition> apps = new ArrayList<>();
        final GatePicture ring = picture();
        final Map<String, GatePicture> pictures = new HashMap<>();
        final List<Map<String, AppsConfig.Spot>> saves = new ArrayList<>();
        TownKeeper keeper = new TownKeeper();
        HubData previous;
        BlockPos home, planks;
        Set<Long> far = Set.of();
        /** The places {@link #withinTown} checked, and every place a logo stood in after a pass ({@link #allListed}). */
        Set<String> listed = Set.of();
        final Set<String> stood = new java.util.TreeSet<>();
        /** The start of every app ID of this test's town. */
        String prefix = "keep-";

        /**
         * Removes the trigger zones of this test's apps. The test world is kept between runs, and a run that failed
         * half way leaves its town's zones in it; other tests expect zones.dat to hold only their own.
         */
        void clearZones(MinecraftServer server) { ZoneData.get(server).remove(zone -> zone.app().startsWith(prefix)); }

        boolean zoneLeft(MinecraftServer server) { return ZoneData.get(server).zones().stream().anyMatch(zone -> zone.app().startsWith(prefix)); }

        TownKeeper.Pass pass(MinecraftServer server) { return pass(server, true); }

        /** One pass, saving places into the fake file as {@code AresOs.saveSpots} does into the real one. */
        TownKeeper.Pass pass(MinecraftServer server, boolean complete) {
            var pass = keeper.keep(server, new TownKeeper.Programs(apps, complete), app -> Optional.of(pictures.getOrDefault(app.id(), ring)), spots -> {
                saves.add(spots);
                apps.replaceAll(app -> spots.containsKey(app.id()) ? app.withSpot(spots.get(app.id()).place(), spots.get(app.id()).group()) : app);
            });
            var hub = HubData.get(server);
            if (hub != null) hub.logos().forEach(logo -> stood.add(logo.place()));
            return pass;
        }

        void change(String id, java.util.function.UnaryOperator<AppDefinition> how) { apps.replaceAll(app -> app.id().equals(id) ? how.apply(app) : app); }
        AppDefinition get(String id) { return apps.stream().filter(app -> app.id().equals(id)).findFirst().orElseThrow(); }
    }

    private static String place(MinecraftServer server, String app) {
        return HubData.get(server).logo(app).map(HubData.Logo::place).orElse("none");
    }

    /** Inside this gate, beyond the neighbouring gate's inspection margin. */
    private static BlockPos loadingMarker(Place place, BlockPos home) {
        return place.origin(home).relative(place.group().right(), HubLayout.SIZE / 2).above(HubLayout.SIZE / 2);
    }

    /** This test's far-away ground is kept between runs, including a run that failed before cleanup. */
    private static void resetArrivalFixture(ServerLevel level, BlockPos home) {
        var from = home.offset(-128, -1, -128);
        var to = home.offset(128, 24, 32);
        var box = new net.minecraft.world.phys.AABB(from.getX(), from.getY(), from.getZ(), to.getX() + 1, to.getY() + 1, to.getZ() + 1);
        level.getEntitiesOfClass(Display.TextDisplay.class, box).forEach(Display.TextDisplay::discard);
        for (var pos : BlockPos.betweenClosed(from, to)) {
            var state = pos.getY() == home.getY() - 1 ? Blocks.GRASS_BLOCK.defaultBlockState() : Blocks.AIR.defaultBlockState();
            if (!level.getBlockState(pos).equals(state)) level.setBlock(pos, state, 2);
        }
    }

    @GameTest(environment = "aresos-test:town_arrival", maxTicks = MAX_TICKS)
    public void aDeferredCategoryMoveEndsTheFirstBuildAndKeepsItsKind(GameTestHelper helper) {
        inTown(helper, 35000, new BlockPos(-128, 0, -128), new BlockPos(128, 0, 32), true, (level, home) -> {
            var server = level.getServer();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var fake = new Fake();
            fake.prefix = "arrival-move-";
            fake.clearZones(server);
            var places = Place.inOrder(AppGroup.INTERNET).limit(40).toList();
            var delayed = new HashSet<BlockPos>();
            for (int i = 0; i < 40; i++) {
                fake.apps.add(app(fake.prefix + i, "App " + i, null, AppGroup.INTERNET, false, true)
                        .withSpot(places.get(i).name(), null)
                        .withSystem(new dev.aresos.config.SystemInfo("user", null, List.of("Network"), null, null, null, null, null)));
                if (i >= 32) delayed.add(loadingMarker(places.get(i), home));
            }
            TownLoading.delayed = (world, pos) -> world == level && delayed.contains(pos);
            try {
                var first = fake.pass(server);
                check(first.lines().isEmpty() && first.pending() && hub.logos().size() == 32, "First partial build: " + first);
                var ids = fake.apps.stream().map(AppDefinition::id).toList();
                String moving = fake.prefix + 0;
                fake.change(moving, app -> app.withSystem(new dev.aresos.config.SystemInfo("user", null, List.of("Game"), null, null, null, null, null)));
                var destination = Place.parse("E0L0").orElseThrow();
                delayed.add(loadingMarker(destination, home));
                var move = fake.pass(server);
                check(ids.equals(fake.apps.stream().map(AppDefinition::id).toList()), "The category change changed IDs");
                check(move.lines().equals(List.of("The town is built: 32 logos. /apps lists them.")) && move.pending()
                        && hub.logo(moving).isEmpty() && destination.name().equals(fake.get(moving).place()), "Deferred move: " + move);
                check(fake.pass(server).lines().isEmpty(), "The unloaded move spoke twice");
                delayed.clear();
                var completed = fake.pass(server);
                check(completed.lines().equals(List.of("The town changed: 8 logos built, 1 moved. /apps lists where your apps stand."))
                        && hub.logos().size() == 40 && place(server, moving).equals("E0L0"), "Completed move: " + completed);
                check(fake.pass(server).lines().isEmpty(), "Completed move spoke twice");

                // A half-loaded redraw keeps the original zone and sign and waits quietly.
                var old = hub.logo(moving).orElseThrow();
                var sign = old.gate().sign().map(level::getEntity).orElseThrow();
                fake.pictures.put(moving, picture(0xff376627));
                TownLoading.delayed = (world, pos) -> world == level && pos.equals(loadingMarker(destination, home));
                var renewal = fake.pass(server);
                check(renewal.lines().isEmpty() && renewal.pending() && level.getEntity(sign.getUUID()) == sign
                        && hub.logo(moving).orElseThrow().equals(old) && ZoneData.get(server).zones().stream().anyMatch(zone -> hub.made(old, zone)),
                        "Deferred renewal: " + renewal);
                check(fake.pass(server).lines().isEmpty(), "A retry spoke while the entrance was still unloaded");
                TownLoading.delayed = null;
                check(fake.pass(server).lines().equals(List.of("The logo of App 0 was renewed.")), "Deferred renewal lost its kind");
            } finally {
                TownLoading.delayed = null;
                try {
                    for (var logo : hub.logos()) Town.remove(server, logo.app());
                } finally {
                    fake.clearZones(server);
                }
            }
        });
    }

    private enum ReplacementOperation { RENEWAL, MOVE }
    private enum ReplacementDestination { ORIGINAL, DIFFERENT, OBSTRUCTED }
    private enum ReplacementOutcome { COMPLETES, CANCELLED, CANCELLED_THEN_RETURNS, RETURNS_BEFORE_RETRY }

    /** Each row runs real keeping passes, including retries before and after its single terminal announcement. */
    @GameTest(environment = "aresos-test:town_replacements", maxTicks = MAX_TICKS)
    public void pendingReplacementsKeepTheirOriginAndAnnounceTheirOutcomeOnce(GameTestHelper helper) {
        inTown(helper, 37000, new BlockPos(-128, 0, -128), new BlockPos(128, 0, 32), true, (level, home) -> {
            var server = level.getServer();
            var fixed = FlatHub.build(level, home);
            int cases = 0;
            for (var operation : ReplacementOperation.values()) for (var destination : ReplacementDestination.values())
                for (var outcome : ReplacementOutcome.values()) for (boolean removalWaits : new boolean[]{false, true}) {
                    String row = operation + "/" + destination + "/" + outcome + "/removalWaits=" + removalWaits;
                    var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), fixed);
                    HubData.store(server, hub);
                    var fake = new Fake();
                    fake.prefix = "replacement-";
                    fake.clearZones(server);
                    String id = fake.prefix + "app";
                    var original = Place.parse("N0L0").orElseThrow();
                    var other = Place.parse("E0L0").orElseThrow();
                    var obstruction = loadingMarker(removalWaits ? other : original, home);
                    fake.apps.add(app(id, "Replacement app", null, AppGroup.INTERNET, false, true).withSpot(original.name(), null)
                            .withSystem(new dev.aresos.config.SystemInfo("user", null, List.of("Network"), null, null, null, null, null)));
                    fake.apps.add(app(fake.prefix + "anchor", "Anchor app", null, AppGroup.INTERNET, false, true).withSpot("N0R0", AppGroup.INTERNET.key()));
                    var delayed = new HashSet<BlockPos>();
                    try {
                        check(fake.pass(server).lines().equals(List.of("The town is built: 2 logos. /apps lists them.")), row + ": initial build");
                        if (operation == ReplacementOperation.RENEWAL) fake.pictures.put(id, picture(0xff376627));
                        else fake.change(id, app -> app.withSystem(new dev.aresos.config.SystemInfo("user", null, List.of("Game"), null, null, null, null, null)));
                        var initialDestination = operation == ReplacementOperation.RENEWAL ? original : other;
                        delayed.add(loadingMarker(initialDestination, home));
                        if (removalWaits) delayed.add(loadingMarker(original, home));
                        TownLoading.delayed = (world, pos) -> world == level && delayed.contains(pos)
                                && (removalWaits || hub.logo(id).isEmpty());
                        boolean redraw = operation == ReplacementOperation.RENEWAL;
                        var originalLogo = hub.logo(id).orElseThrow();
                        if (redraw) {
                            // Delay either the entrance scan or just the larger sign-space check.
                            var source = Town.plan(hub, fake.get(id), original, fake.ring);
                            var marker = removalWaits ? loadingMarker(original, home) : source.signSpace().getLast();
                            TownLoading.delayed = (world, pos) -> world == level && !delayed.isEmpty() && pos.equals(marker);
                        }
                        for (int retry = 0; retry < 3; retry++) {
                            var waiting = fake.pass(server);
                            var messages = waiting.lines();
                            check(waiting.pending() && (redraw ? hub.logo(id).equals(Optional.of(originalLogo)) : hub.logo(id).isPresent() == removalWaits)
                                    && messages.isEmpty(),
                                    row + ": waiting " + retry + ": " + waiting);
                        }

                        // The destination changes after removal, without a failed build promoting its kind.
                        boolean changeGroup = destination == ReplacementDestination.DIFFERENT
                                || destination == ReplacementDestination.OBSTRUCTED && removalWaits;
                        String category = changeGroup ? "Game" : "Network";
                        fake.change(id, app -> app.withSpot((changeGroup ? other : original).name(), null)
                                .withSystem(new dev.aresos.config.SystemInfo("user", null, List.of(category), null, null, null, null, null)));
                        if (destination == ReplacementDestination.OBSTRUCTED) level.setBlock(obstruction, Blocks.GLASS.defaultBlockState(), 2);

                        // An edit made in the still-standing source pins it. A blocked empty destination is still skipped.
                        boolean edited = redraw && destination == ReplacementDestination.OBSTRUCTED && !removalWaits;
                        boolean cancelled = outcome == ReplacementOutcome.CANCELLED || outcome == ReplacementOutcome.CANCELLED_THEN_RETURNS;
                        if (cancelled || outcome == ReplacementOutcome.RETURNS_BEFORE_RETRY) {
                            var returning = fake.get(id);
                            // Exercise all three reasons for an app to stop being wanted, including a missing app record.
                            switch (destination) {
                                case ORIGINAL -> fake.change(id, app -> app.withMine(false));
                                case DIFFERENT -> fake.change(id, app -> app.withAbsent(true));
                                case OBSTRUCTED -> fake.apps.removeIf(app -> app.id().equals(id));
                            }
                            String down = switch (destination) {
                                case ORIGINAL -> "Replacement app left My apps. Its logo came down.";
                                case DIFFERENT -> "Replacement app is no longer installed. Its logo came down; its place is kept for its return.";
                                case OBSTRUCTED -> "The logo of Replacement app came down: the app is gone from your apps file.";
                            };
                            if (cancelled) {
                                var cancellation = fake.pass(server);
                                String retained = "The logo of Replacement app stays because you built on it. Use /aresos hub clear " + id + " to take it down.";
                                check(cancellation.lines().equals(removalWaits ? List.of() : List.of(edited ? retained : down)),
                                        row + ": cancellation " + cancellation);
                                for (int retry = 0; retry < 3; retry++) check(fake.pass(server).lines().isEmpty(), row + ": cancellation repeated");
                                // If removal was refused, the standing logo's ordinary removal path speaks when loaded.
                                if (outcome == ReplacementOutcome.CANCELLED) {
                                    delayed.clear();
                                    check(fake.pass(server).lines().equals(removalWaits ? List.of(down) : List.of()), row + ": final removal");
                                    check(hub.logo(id).isPresent() == edited, row + ": wrong standing logo after cancellation");
                                    for (int retry = 0; retry < 3; retry++) check(fake.pass(server).lines().isEmpty(), row + ": removal repeated");
                                    cases++;
                                    continue;
                                }
                            } else {
                                // An incomplete catalogue cannot cancel a replacement; its app can return before retry.
                                check(fake.pass(server, false).lines().isEmpty(), row + ": incomplete catalogue spoke");
                            }
                            fake.apps.removeIf(app -> app.id().equals(id));
                            fake.apps.add(returning);
                        }

                        delayed.clear();
                        var complete = fake.pass(server);
                        var at = Place.parse(hub.logo(id).orElseThrow().place()).orElseThrow();
                        boolean moved = !at.equals(original);
                        check(moved == (destination != ReplacementDestination.ORIGINAL && !edited), row + ": wrong destination " + at);
                        if (destination == ReplacementDestination.DIFFERENT) check(at.equals(other), row + ": category destination " + at);
                        if (destination == ReplacementDestination.OBSTRUCTED) check(level.getBlockState(obstruction).is(Blocks.GLASS), row + ": obstruction removed");
                        boolean fresh = outcome == ReplacementOutcome.CANCELLED_THEN_RETURNS && !removalWaits && !edited;
                        boolean unchanged = removalWaits && operation == ReplacementOperation.MOVE && !moved;
                        String expected = fresh ? "Replacement app stands in " + at.group().title() + ", " + at.group().outward().getSerializedName() + "."
                                : moved ? "Replacement app moved to " + at.group().title() + ", " + at.group().outward().getSerializedName() + "."
                                : "The logo of Replacement app was renewed.";
                        var ordinary = complete.lines().stream().filter(line -> !line.contains("blocked by something of yours")).toList();
                        check(ordinary.equals(unchanged ? List.of() : List.of(expected)), row + ": completion " + complete);
                        check(complete.lines().size() == ordinary.size() + (destination == ReplacementDestination.OBSTRUCTED && !edited ? 1 : 0),
                                row + ": unexpected WAY lines " + complete);
                        for (int retry = 0; retry < 3; retry++) check(fake.pass(server).lines().isEmpty(), row + ": completion repeated");
                        cases++;
                    } catch (AssertionError error) {
                        throw new AssertionError(row + ": " + error.getMessage(), error);
                    } finally {
                        TownLoading.delayed = null;
                        level.setBlock(obstruction, Blocks.AIR.defaultBlockState(), 2);
                        try {
                            for (var logo : hub.logos()) dismantleFixture(level, hub, logo);
                        } finally {
                            fake.clearZones(server);
                        }
                    }
                }
            check(cases == 48, "Replacement table did not cover all 48 rows: " + cases);
            dev.aresos.AresOs.LOGGER.info("54 replacement table: all {} rows passed, with repeated pending and terminal passes", cases);
        });
    }

    /**
     * HUB.md 3.4 with a fake program list and drawn pictures: never on an incomplete list or in a town of other rules;
     * the first build (pinned first); a pass in step that changes nothing; hub.dat written again by an older mod; the
     * refusal and explosion rules; a newcomer; a blocked place; a place changing hands; a logo renewed; a removal his
     * torch refuses; a light he changed; a place that is not loaded, built once it is. Its own batch and ground.
     */
    @GameTest(environment = KEEP_BATCH, maxTicks = MAX_TICKS)
    public void theTownKeepsInStepWithHisApps(GameTestHelper helper) {
        var level = helper.getLevel();
        BlockPos column = helper.absolutePos(BlockPos.ZERO).offset(17000, 0, 0);
        var near = town(column);
        var fake = new Fake();
        hold(level, near, true);
        helper.startSequence()
                .thenWaitUntil(waitFor(helper, level, near, () -> loaded(level, near), "The town's chunks are not loaded yet", () -> { }))
                .thenExecute(() -> keeping(fake, level, near, false, () -> keepingNear(fake, level, column)))
                .thenWaitUntil(waitFor(helper, level, near, () -> loaded(level, fake.far), "The far place is not loaded yet", () -> {
                    fake.clearZones(level.getServer());
                    letGo(fake, level, Set.of());
                }))
                .thenExecute(() -> keeping(fake, level, near, true, () -> keepingFar(fake, level)))
                .thenSucceed();
    }

    private interface Part { void run() throws IOException; }

    /** Runs a part; after the last one, or when one fails, puts back the server's hub record and lets go of the chunks. */
    private static void keeping(Fake fake, ServerLevel level, Set<Long> near, boolean last, Part part) {
        var server = level.getServer();
        boolean desktop = DesktopWorld.isEnabled(server);
        boolean done = false;
        try {
            DesktopWorld.setEnabled(server, true);
            part.run();
            done = true;
        } catch (IOException error) {
            throw new AssertionError(error.getMessage(), error);
        } finally {
            DesktopWorld.setEnabled(server, desktop);
            if (last || !done) {
                if (!done) fake.clearZones(level.getServer());
                letGo(fake, level, near);
            }
        }
    }

    /** Puts back the server's hub record and lets go of the far chunks and of {@code near}. */
    private static void letGo(Fake fake, ServerLevel level, Set<Long> near) {
        if (fake.previous != null) HubData.store(level.getServer(), fake.previous);
        hold(level, near, false);
        hold(level, fake.far, false);
    }

    private static void keepingNear(Fake fake, ServerLevel level, BlockPos column) throws IOException {
        var server = level.getServer();
        fake.previous = HubData.get(server);
        BlockPos home = new BlockPos(column.getX(), level.getHeight(Heightmap.Types.WORLD_SURFACE, column.getX(), column.getZ()), column.getZ());
        check(level.getBlockState(home.below()).is(Blocks.GRASS_BLOCK) && level.getBlockState(home).isAir(), "Fixture: no grass surface at " + home);
        fake.home = home;
        fake.clearZones(server);
        var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
        HubData.store(server, hub);
        var before = snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2));
        fake.apps.addAll(List.of(
                app("keep-discord", "Discord", "discord", AppGroup.INTERNET, false, true),
                app("keep-chrome", "Chrome", "chrome", AppGroup.INTERNET, true, true),
                app("keep-gone", "Gone App", null, AppGroup.INTERNET, false, true).withAbsent(true).withSpot("N1R0", "internet"),
                app("keep-far", "Far", null, AppGroup.INTERNET, false, true).withSpot("N40L0", "internet"),
                app("keep-spotify", "Spotify", "spotify", AppGroup.WORK_MEDIA, false, false),
                app("keep-mail", "Mail", "mail", AppGroup.INTERNET, false, false)));
        // Every place this test builds in lies inside the ground it holds (the far place has ground of its own).
        fake.listed = withinTown(hub, fake.get("keep-spotify"), fake.ring, "N0L0", "N0R0", "N1L0", "N1R0", "W0L0");

        // Never on an incomplete list; never in a town that other rules built.
        var none = fake.pass(server, false);
        check(none.lines().isEmpty() && !none.pending() && hub.logos().isEmpty() && fake.saves.isEmpty(), "An incomplete list changed the town");
        var other = new HubData("flat-0", HubLayout.numbers(), hub.home(), hub.fixed());
        HubData.store(server, other);
        check(fake.pass(server).lines().isEmpty() && other.logos().isEmpty() && fake.saves.isEmpty(), "A town of other rules was kept by these");
        HubData.store(server, hub);

        // The first build: pinned first, so Chrome gets N0L0 although Discord comes first in the file. The far place
        // is not loaded: its build and the first-build total wait; its place stays saved.
        var first = fake.pass(server);
        // Package 54: a first build spans its later passes, up to the bound.
        check(first.lines().isEmpty(), "An incomplete first build spoke too soon: " + first.lines());
        check(place(server, "keep-chrome").equals("N0L0") && place(server, "keep-discord").equals("N0R0") && hub.logos().size() == 2, "Day one: " + hub.logos());
        check(first.pending() && first.pictures().isEmpty(), "The far place's build does not wait: " + first);
        check("N0L0".equals(fake.get("keep-chrome").place()) && "N0R0".equals(fake.get("keep-discord").place())
                && "N1R0".equals(fake.get("keep-gone").place()) && "N40L0".equals(fake.get("keep-far").place())
                && "internet".equals(fake.get("keep-chrome").group()), "Saved places: " + fake.apps);

        // In step: nothing changes, nothing is said, nothing is saved.
        int saves = fake.saves.size();
        var again = fake.pass(server);
        check(again.lines().isEmpty() && fake.saves.size() == saves && hub.logos().size() == 2, "A pass in step changed something: " + again.lines());

        // hub.dat written again in package 32's shape (an older mod changed a pad block): the town is still known, and
        // nothing is built a second time one place on.
        var rewritten = HubData.CODEC.parse(NbtOps.INSTANCE, HubData.CODEC.encodeStart(NbtOps.INSTANCE, hub).getOrThrow()).getOrThrow();
        HubData.store(server, rewritten);
        var afterRewrite = fake.pass(server);
        check(afterRewrite.lines().isEmpty() && HubData.get(server).logos().size() == 2 && fake.saves.size() == saves, "After hub.dat was written again: " + afterRewrite.lines());

        // Protection: the refusal names a town logo; explosions spare it in Build mode too, the pad only outside it.
        var town = HubData.get(server);
        var logoBlock = town.logo("keep-chrome").orElseThrow().gate().placed().getFirst().pos();
        check(town.refusal(level, logoBlock).startsWith("The logo of Chrome is part of the town and protected."), "Refusal: " + town.refusal(level, logoBlock));
        check(town.refusal(level, home.below()).startsWith("The home pad and roads are protected.") && town.refusal(level, home.offset(30, -1, 30)) == null, "The pad's refusal");
        check(town.sparesFromExplosion(level, logoBlock, true) && town.sparesFromExplosion(level, logoBlock, false)
                && !town.sparesFromExplosion(level, home.below(), true) && town.sparesFromExplosion(level, home.below(), false)
                && !town.sparesFromExplosion(level, home.offset(30, -1, 30), false), "What explosions spare");

        // A newcomer joins My apps.
        fake.change("keep-spotify", app -> app.withMine(true));
        var joined = fake.pass(server);
        check(joined.lines().equals(List.of("The town is built: 2 logos. /apps lists them.",
                "Spotify is new. It stands in Work & Media, west. /spotify opens it.")) && place(server, "keep-spotify").equals("W0L0"),
                "A newcomer: " + joined.lines());

        // A missing trigger zone (review fixes 1, step B, point 5): a mod of packages 33 to 35 took Spotify's away with
        // `zone remove`. A pass puts it back as the town made it and says nothing; a zone of his in its place keeps it
        // out, said once, and stays; once his zone is gone, the next pass puts the doorway back.
        var spotifyLogo = HubData.get(server).logo("keep-spotify").orElseThrow();
        var doorway = ZoneData.get(server).zones().stream().filter(zone -> zone.id().equals(spotifyLogo.zone())).findFirst().orElseThrow();
        ZoneData.get(server).remove(zone -> zone.id().equals(spotifyLogo.zone()));
        var restored = fake.pass(server);
        check(restored.lines().isEmpty() && ZoneData.get(server).zones().contains(doorway), "The missing zone: " + restored.lines());
        ZoneData.get(server).remove(zone -> zone.id().equals(spotifyLogo.zone()));
        var hisZone = new AppZone("keep-his-zone", "keep-his", doorway.dimension(), doorway.min(), doorway.max(), doorway.exit(), List.of());
        ZoneData.get(server).add(hisZone);
        var claimed = fake.pass(server);
        check(claimed.lines().equals(List.of("The logo of Spotify opens nothing: its doorway's zone is gone and a zone of yours is in its place."))
                && ZoneData.get(server).zones().contains(hisZone) && ZoneData.get(server).zones().stream().noneMatch(zone -> zone.id().equals(spotifyLogo.zone())),
                "A zone of his in the doorway's place: " + claimed.lines());
        check(fake.pass(server).lines().isEmpty(), "The missing doorway was said twice");
        ZoneData.get(server).remove(zone -> zone.equals(hisZone));
        var back = fake.pass(server);
        check(back.lines().isEmpty() && ZoneData.get(server).zones().contains(doorway), "The doorway after his zone went: " + back.lines());

        // A blocked place: his planks in N1L0's box. Mail stands one place on, in the place the absent app remembered.
        var n1l0 = Town.plan(town, fake.get("keep-mail"), Place.parse("N1L0").orElseThrow(), fake.ring);
        fake.planks = n1l0.at(1, 3, 3);
        level.setBlockAndUpdate(fake.planks, Blocks.OAK_PLANKS.defaultBlockState());
        fake.change("keep-mail", app -> app.withMine(true));
        var blocked = fake.pass(server);
        check(blocked.lines().equals(List.of("Mail is new. It stands in Internet, north. /mail opens it.",
                "N1L0 is blocked by something of yours, so Mail stands at N1R0.")), "A blocked place: " + blocked.lines());
        check(place(server, "keep-mail").equals("N1R0") && level.getBlockState(fake.planks).is(Blocks.OAK_PLANKS) && fake.get("keep-gone").place() == null,
                "His planks, or the remembered place");

        // A place changing hands (package 37's swap): both come down, then both are built, in one pass.
        fake.change("keep-chrome", app -> app.withSpot("N1R0", app.group()));
        fake.change("keep-mail", app -> app.withSpot("N0L0", app.group()));
        var swapped = fake.pass(server);
        check(swapped.lines().equals(List.of("Chrome moved to Internet, north. /chrome opens it.", "Mail moved to Internet, north. /mail opens it.")),
                "A swap: " + swapped.lines());
        check(place(server, "keep-chrome").equals("N1R0") && place(server, "keep-mail").equals("N0L0"), "After the swap");

        // Renewed in place: a new picture and a new name, one line.
        fake.pictures.put("keep-spotify", picture(0xff8f2d2d));
        fake.change("keep-spotify", app -> app("keep-spotify", "Spotify Music", "spotify", AppGroup.WORK_MEDIA, false, true).withSpot(app.place(), app.group()));
        var renewed = fake.pass(server);
        var spotify = HubData.get(server).logo("keep-spotify").orElseThrow();
        check(renewed.lines().equals(List.of("The logo of Spotify Music was renewed.")) && spotify.place().equals("W0L0")
                && spotify.picture().equals(fake.pictures.get("keep-spotify").hash()) && spotify.name().equals("Spotify Music")
                && level.getEntity(spotify.gate().sign().orElseThrow()) instanceof Display.TextDisplay, "Renewed: " + renewed.lines() + " " + spotify);

        // A removal his torch refuses: Chrome's logo stays, said once; it comes down once the torch is gone.
        var chromePlan = Town.plan(HubData.get(server), fake.get("keep-chrome"), Place.parse("N1R0").orElseThrow(), fake.ring);
        BlockPos torch = chromePlan.doormat().getFirst().above();
        level.setBlockAndUpdate(torch, Blocks.TORCH.defaultBlockState());
        fake.change("keep-chrome", app -> app.withAbsent(true));
        var stays = fake.pass(server);
        check(stays.lines().size() == 1 && stays.lines().getFirst().startsWith("The logo of Chrome stays: ") && stays.lines().getFirst().contains("torch"),
                "A refused removal: " + stays.lines());
        check(place(server, "keep-chrome").equals("N1R0") && level.getBlockState(torch).is(Blocks.TORCH), "The logo or his torch went");
        check(fake.pass(server).lines().isEmpty(), "The refusal was said twice");
        level.setBlockAndUpdate(torch, Blocks.AIR.defaultBlockState());
        var gone = fake.pass(server);
        check(gone.lines().equals(List.of("Chrome is no longer installed. Its logo came down; its place is kept for its return.")), "Chrome gone: " + gone.lines());
        check(place(server, "keep-chrome").equals("none") && "N1R0".equals(fake.get("keep-chrome").place()), "Chrome's place is not remembered");

        // A redraw leaves a dim or wet lamp alone. Restoring it to full and dry gives it back on the next redraw.
        var mailPlan = Town.plan(town, fake.get("keep-mail"), Place.parse("N0L0").orElseThrow(), fake.ring);
        BlockPos light = mailPlan.lights().getFirst(), wet = mailPlan.lights().getLast();
        var full = Blocks.LIGHT.defaultBlockState().setValue(LightBlock.LEVEL, 15);
        var dim = full.setValue(LightBlock.LEVEL, 3);
        var water = full.setValue(LightBlock.WATERLOGGED, true);
        level.setBlockAndUpdate(light, dim);
        level.setBlockAndUpdate(wet, water);
        fake.pictures.put("keep-mail", picture(0xff8f2d2d));
        var edited = fake.pass(server);
        check(edited.lines().contains("The logo of Mail was renewed.") && level.getBlockState(light).equals(dim)
                && level.getBlockState(wet).equals(water) && !town.holds(level, light) && !town.holds(level, wet), "Edited lights: " + edited);
        level.setBlockAndUpdate(light, full);
        level.setBlockAndUpdate(wet, full);
        fake.pictures.remove("keep-mail");
        check(fake.pass(server).lines().contains("The logo of Mail was renewed.") && town.holds(level, light) && town.holds(level, wet),
                "A redraw did not reclaim restored lights");
        fake.change("keep-mail", app -> app.withMine(false));
        var left = fake.pass(server);
        check(left.lines().equals(List.of("Mail left My apps. Its logo came down.")), "Mail left: " + left.lines());
        var area = new HashSet<BlockPos>(mailPlan.space());
        area.addAll(mailPlan.floor());
        area.addAll(mailPlan.doormat());
        area.addAll(mailPlan.blocks().keySet());
        for (var pos : area) check(level.getBlockState(pos).equals(before.get(pos)), "After Mail left " + pos.subtract(home) + " is " + level.getBlockState(pos));
        level.setBlockAndUpdate(light, Blocks.AIR.defaultBlockState());
        level.setBlockAndUpdate(wet, Blocks.AIR.defaultBlockState());

        // The far place: still waiting. Its chunks are loaded next, with a ticket of this test's own.
        var farPlan = Town.plan(HubData.get(server), fake.get("keep-far"), Place.parse("N40L0").orElseThrow(), fake.ring);
        fake.far = chunks(farPlan.origin().offset(-24, 0, -24), farPlan.origin().offset(24, 0, 24));
        check(!loaded(level, fake.far) && place(server, "keep-far").equals("none") && fake.pass(server).pending(), "The far place is loaded or built");
        hold(level, fake.far, true);
    }

    private static void keepingFar(Fake fake, ServerLevel level) {
        var server = level.getServer();
        var far = fake.pass(server);
        // Its logo stands; the north road to it (step 3) still waits for the ground between, which nobody loaded.
        var hub = HubData.get(server);
        int middle = (HubLayout.avenueEnd(5) + HubLayout.avenueEnd(38)) / 2;
        BlockPos road = AppGroup.INTERNET.block(hub.home().pos(), middle, 0, -1);
        boolean between = level.hasChunkAt(road) && level.areEntitiesLoaded(ChunkPos.pack(road));
        check(far.lines().equals(List.of("Far stands in Internet, north.")) && far.pending() && !between && place(server, "keep-far").equals("N40L0"),
                "When its place is loaded: " + far.lines() + " pending " + far.pending() + ", the road's ground between loaded " + between
                        + ", hub blocks " + hub.fixed().blocks().size());

        // Everything leaves My apps: the town comes down and nothing of it is left; no road waits any more.
        fake.apps.replaceAll(app -> app.withMine(false));
        var empty = fake.pass(server);
        check(empty.lines().size() == 3 && !empty.pending() && HubData.get(server).logos().isEmpty(), "Taking the town down: " + empty.lines());
        check(!fake.zoneLeft(server), "A zone of the town stayed");
        level.setBlockAndUpdate(fake.planks, Blocks.AIR.defaultBlockState());
        // The far place stands on ground of its own (fake.far), outside the town's.
        var listed = new java.util.TreeSet<>(fake.listed);
        listed.add("N40L0");
        allListed(fake.stood, listed);
    }

    private static final String REBUILD_BATCH = "aresos-test:town_rebuild";

    /**
     * Step 3 in one town of its own: a fresh flat home whose apps file already holds places (another world's) gets
     * that town, said in one line; roads that grow with their group and never shrink, and only over untouched grass;
     * the counts on the group names; a logo drawn by an older converter and a changed short name, renewed in place;
     * and {@code hub rebuild} with a block he changed inside a logo.
     */
    @GameTest(environment = REBUILD_BATCH, maxTicks = MAX_TICKS)
    public void roadsCountsRenewalsAndRebuildInAFreshFlatHome(GameTestHelper helper) {
        var level = helper.getLevel();
        BlockPos column = helper.absolutePos(BlockPos.ZERO).offset(19000, 0, 0);
        var near = chunks(column.offset(-80, 0, -80), column.offset(80, 0, 80));
        var fake = new Fake();
        fake.prefix = "re-";
        hold(level, near, true);
        helper.startSequence()
                .thenWaitUntil(waitFor(helper, level, near, () -> loaded(level, near), "The town's chunks are not loaded yet", () -> { }))
                .thenExecute(() -> keeping(fake, level, near, true, () -> stepThree(fake, level, column)))
                .thenSucceed();
    }

    /** Records an app's standing logo as drawn by the converter before this one, as a world of the older mod holds it. */
    private static void older(HubData hub, String app) {
        var logo = hub.logo(app).orElseThrow();
        hub.remove(app);
        hub.add(new HubData.Logo(logo.app(), logo.place(), logo.picture(), GatePicture.CONVERTER - 1, logo.name(), logo.shortName(), logo.zone(), logo.gate()));
    }

    private static String text(ServerLevel level, java.util.UUID entity) {
        return ((dev.aresos.mixin.TextDisplayAccess) level.getEntity(entity)).aresos$text().getString();
    }

    private static List<String> names(ServerLevel level, HubData hub) {
        return hub.fixed().names().stream().map(id -> text(level, id)).toList();
    }

    /** Whether the avenue of a group is paved and recorded at this outward index, all five blocks. */
    private static boolean paved(ServerLevel level, HubData hub, AppGroup group, int outward) {
        for (int sideways = -2; sideways <= 2; sideways++) {
            var pos = group.block(hub.home().pos(), outward, sideways, -1);
            if (!Placing.id(level.getBlockState(pos)).equals(sideways == 0 ? group.concrete() : HubLayout.PAVING) || !hub.holds(level, pos)) return false;
        }
        return true;
    }

    private static boolean grass(ServerLevel level, HubData hub, AppGroup group, int outward) {
        for (int sideways = -2; sideways <= 2; sideways++)
            if (!level.getBlockState(group.block(hub.home().pos(), outward, sideways, -1)).is(Blocks.GRASS_BLOCK)) return false;
        return true;
    }

    private static void stepThree(Fake fake, ServerLevel level, BlockPos column) throws IOException {
        var server = level.getServer();
        fake.previous = HubData.get(server);
        BlockPos home = new BlockPos(column.getX(), level.getHeight(Heightmap.Types.WORLD_SURFACE, column.getX(), column.getZ()), column.getZ());
        check(level.getBlockState(home.below()).is(Blocks.GRASS_BLOCK) && level.getBlockState(home).isAir(), "Fixture: no grass surface at " + home);
        fake.clearZones(server);
        var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
        HubData.store(server, hub);
        check(names(level, hub).equals(List.of("INTERNET", "GAMES", "SYSTEM & TOOLS", "WORK & MEDIA")), "A new flat home's names: " + names(level, hub));

        // Point 6: a new world gets the same town. The apps file brings places from another world, not the ones a first
        // build would give (Discord left of Chrome, Lunar Client in the second row). Six changes are said in one line.
        fake.apps.addAll(List.of(
                app("re-chrome", "Chrome", "chrome", AppGroup.INTERNET, true, true).withSpot("N0R0", "internet"),
                app("re-discord", "Discord", "discord", AppGroup.INTERNET, false, true).withSpot("N0L0", "internet"),
                app("re-lunar", "Lunar Client", "lunar", AppGroup.GAMES, false, true).withSpot("E1L0", "games"),
                app("re-terminal", "Terminal", "terminal", AppGroup.SYSTEM_TOOLS, true, true).withSpot("S0R0", "system_tools"),
                app("re-notepad", "Notepad", null, AppGroup.SYSTEM_TOOLS, false, true).withSpot("S0L0", "system_tools"),
                app("re-spotify", "Spotify", "spotify", AppGroup.WORK_MEDIA, false, true).withSpot("W0R0", "work_media"),
                app("re-mail", "Mail", "mail", AppGroup.INTERNET, false, false).withSpot("N2L1", "internet")));
        var first = fake.pass(server);
        check(first.lines().equals(List.of("The town is built: 6 logos. /apps lists them.")) && !first.pending(), "A fresh home: " + first.lines());
        for (var app : fake.apps) if (app.mine()) check(place(server, app.id()).equals(app.place()), app.id() + " stands at " + place(server, app.id()));
        check(fake.saves.isEmpty(), "A place was given out again: " + fake.saves);

        // Point 2: the counts. Point 1: the east road reaches row 1; the others end where package 32 ended them.
        check(names(level, hub).equals(List.of("INTERNET \u00b7 2", "GAMES \u00b7 1", "SYSTEM & TOOLS \u00b7 2", "WORK & MEDIA \u00b7 1")),
                "The counts: " + names(level, hub));
        for (int outward = 3; outward <= HubLayout.avenueEnd(1); outward++) check(paved(level, hub, AppGroup.GAMES, outward), "East road at " + outward);
        check(grass(level, hub, AppGroup.GAMES, HubLayout.avenueEnd(1) + 1), "The east road is paved too far");
        check(paved(level, hub, AppGroup.INTERNET, 24) && grass(level, hub, AppGroup.INTERNET, 25), "The north road changed without a reason");

        // A road grows with its group, over untouched grass only: his cobblestone on the way stays, its grass unpaved.
        BlockPos cobble = AppGroup.INTERNET.block(home, 30, 1, 0);
        level.setBlockAndUpdate(cobble, Blocks.COBBLESTONE.defaultBlockState());
        fake.change("re-mail", app -> app.withMine(true));
        var joined = fake.pass(server);
        check(joined.lines().equals(List.of("Mail stands in Internet, north. /mail opens it.")) && place(server, "re-mail").equals("N2L1"), "Mail: " + joined.lines());
        for (int outward = 25; outward <= HubLayout.avenueEnd(2); outward++)
            if (outward != 30) check(paved(level, hub, AppGroup.INTERNET, outward), "North road at " + outward);
        check(level.getBlockState(cobble).is(Blocks.COBBLESTONE) && level.getBlockState(cobble.below()).is(Blocks.GRASS_BLOCK) && !hub.holds(level, cobble.below()),
                "The road went under his cobblestone");
        check(grass(level, hub, AppGroup.INTERNET, HubLayout.avenueEnd(2) + 1), "The north road is paved too far");
        check(text(level, hub.fixed().names().getFirst()).equals("INTERNET \u00b7 3"), "A join is not counted");

        // ... and never shrinks: Mail leaves, its road stays.
        fake.change("re-mail", app -> app.withMine(false));
        var left = fake.pass(server);
        check(left.lines().equals(List.of("Mail left My apps. Its logo came down.")), "Mail left: " + left.lines());
        for (int outward = 25; outward <= HubLayout.avenueEnd(2); outward++)
            if (outward != 30) check(paved(level, hub, AppGroup.INTERNET, outward), "The north road shrank at " + outward);
        check(text(level, hub.fixed().names().getFirst()).equals("INTERNET \u00b7 2"), "A leave is not counted");

        // Point 4: a logo drawn by another converter is renewed in place by itself.
        older(hub, "re-chrome");
        var converted = fake.pass(server);
        check(converted.lines().equals(List.of("The logo of Chrome was renewed.")) && hub.logo("re-chrome").orElseThrow().converter() == GatePicture.CONVERTER
                && place(server, "re-chrome").equals("N0R0"), "Another converter: " + converted.lines());

        // Point 5: the sign's second line follows the main short name.
        check(text(level, hub.logo("re-chrome").orElseThrow().gate().sign().orElseThrow()).equals("Chrome\n/chrome"), "Chrome's sign");
        fake.change("re-chrome", app -> app.withNames(List.of("web", "chrome")));
        var renamed = fake.pass(server);
        var signed = hub.logo("re-chrome").orElseThrow();
        check(renamed.lines().equals(List.of("The logo of Chrome was renewed.")) && signed.shortName().equals(Optional.of("web"))
                && text(level, signed.gate().sign().orElseThrow()).equals("Chrome\n/web") && signed.place().equals("N0R0"), "A new short name: " + renamed.lines());
        check(fake.pass(server).lines().isEmpty(), "A pass in step changed something");

        // Package 39, point 4: the first visit after the rules of the logos changed. Every standing logo was drawn by
        // the older converter and is renewed where it stands, in one pass: five are said one by one, six (as forty
        // would be) in one line.
        var standing = hub.logos().stream().map(HubData.Logo::app).sorted().toList();
        check(standing.equals(List.of("re-chrome", "re-discord", "re-lunar", "re-notepad", "re-spotify", "re-terminal")), "Fixture: the six logos " + standing);
        var places = new java.util.HashMap<String, String>();
        for (String app : standing) places.put(app, place(server, app));
        for (int count : new int[]{5, 6}) {
            for (String app : standing.subList(0, count)) older(hub, app);
            var visit = fake.pass(server);
            var said = visit.lines().stream().sorted().toList();
            check(count == 5 ? said.equals(List.of("The logo of Chrome was renewed.", "The logo of Discord was renewed.", "The logo of Lunar Client was renewed.",
                            "The logo of Notepad was renewed.", "The logo of Spotify was renewed."))
                    : said.equals(List.of("The town changed: 6 logos renewed. /apps lists where your apps stand.")), count + " logos of the older converter: " + visit.lines());
            for (String app : standing) check(hub.logo(app).orElseThrow().converter() == GatePicture.CONVERTER && place(server, app).equals(places.get(app)),
                    app + " after the renewal of " + count + ": converter " + hub.logo(app).orElseThrow().converter() + " at " + place(server, app));
            check(fake.pass(server).lines().isEmpty(), "A second visit renewed again");
        }

        // Hub rebuild redraws Discord around his glass at N0L0. Every doorway and his cobblestone stay.
        var discord = hub.logo("re-discord").orElseThrow();
        var plan = Town.plan(hub, fake.get("re-discord"), Place.parse("N0L0").orElseThrow(), fake.ring);
        BlockPos glass = plan.blocks().keySet().stream().filter(pos -> pos.getY() == home.getY() + 6).findFirst().orElseThrow();
        level.setBlockAndUpdate(glass, Blocks.GLASS.defaultBlockState());
        check(!hub.holds(level, glass) && discord.gate().placed().stream().anyMatch(block -> block.pos().equals(glass)), "Fixture: the glass");
        var zones = hub.logos().stream().map(HubData.Logo::zone).toList();
        var rebuilt = fake.keeper.rebuild(server, new TownKeeper.Programs(fake.apps, true), app -> Optional.of(fake.ring), spots -> {
            fake.saves.add(spots);
            fake.apps.replaceAll(app -> spots.containsKey(app.id()) ? app.withSpot(spots.get(app.id()).place(), spots.get(app.id()).group()) : app);
        });
        check(rebuilt.lines().equals(List.of("The town was rebuilt from the rules: 6 logos built again.")), "Rebuild: " + rebuilt.lines());
        check(level.getBlockState(glass).is(Blocks.GLASS) && level.getBlockState(cobble).is(Blocks.COBBLESTONE), "His glass or cobblestone went");
        check(place(server, "re-discord").equals("N0L0") && "N0L0".equals(fake.get("re-discord").place()), "Discord kept its place");
        for (var app : List.of("re-chrome", "re-lunar", "re-terminal", "re-notepad", "re-spotify"))
            check(place(server, app).equals(fake.get(app).place()), app + " moved in the rebuild");
        check(hub.logos().stream().map(HubData.Logo::zone).toList().equals(zones), "Rebuild interrupted a doorway");
        check(text(level, hub.fixed().names().getFirst()).equals("INTERNET \u00b7 2"), "The rebuild's count");

        // Restoring his glass to the planned block and redrawing releases this entrance too.
        level.setBlockAndUpdate(glass, block(plan.blocks().get(glass)));
        fake.keeper.rebuild(server, new TownKeeper.Programs(fake.apps, true), app -> Optional.of(fake.ring), spots -> {});
        check(hub.holds(level, glass), "Rebuild did not reclaim the restored panel");

        // The town comes down: one line for six, and nothing of it is left but his things.
        fake.apps.replaceAll(app -> app.withMine(false));
        var empty = fake.pass(server);
        check(empty.lines().equals(List.of("The town changed: 6 logos taken down. /apps lists where your apps stand.")) && hub.logos().isEmpty(),
                "Taking the town down: " + empty.lines());
        check(!fake.zoneLeft(server), "A zone of the town stayed");
        check(names(level, hub).equals(List.of("INTERNET \u00b7 0", "GAMES \u00b7 0", "SYSTEM & TOOLS \u00b7 0", "WORK & MEDIA \u00b7 0")), "Empty: " + names(level, hub));
        level.setBlockAndUpdate(glass, Blocks.AIR.defaultBlockState());
        level.setBlockAndUpdate(cobble, Blocks.AIR.defaultBlockState());
    }

    private static final String SEAL_BATCH = "aresos-test:town_seal";

    /**
     * Review fixes 1 (points 1 to 4) and 2 (point 1) through the world's own files: a normal save is sealed when the
     * world is read again; a whole-world copy, opened as the game opens a world, stays sealed; an earlier town.dat put
     * back alone (a subset of the logos that stand, or none) freezes the whole town, which then builds, removes and
     * paves nothing for any app, and a save does not seal it; a hub.dat of another home, an unreadable town.dat and
     * one with overlapping records are refused and kept, and the town does nothing in that world; the review's
     * scenario (an older mod saved the world after he rebuilt a block of a logo with the same block) freezes the
     * town, so that block stays, a newcomer gets no logo, {@code hub rebuild} refuses, a save and reopen stay frozen,
     * and {@code hub trust} from a source that is not the host is refused; trust lets the pass run and the next save
     * renews the seal; a town.dat restored from a backup, or one moved away, is unsealed; an empty town whose seal
     * shows an empty town needs no trust. Between the first save and the rest, the town goes on from its records read
     * back from the files (step B, point 7). Its own batch and ground; the copies are made beside the test world and
     * removed.
     */
    @GameTest(environment = SEAL_BATCH, maxTicks = MAX_TICKS)
    public void theTownTrustsItsRecordsOnlyWhileTheWorldWasSavedWithThem(GameTestHelper helper) {
        var level = helper.getLevel();
        BlockPos column = helper.absolutePos(BlockPos.ZERO).offset(21000, 0, 0);
        var near = town(column);
        var fake = new Fake();
        fake.prefix = "seal-";
        hold(level, near, true);
        helper.startSequence()
                .thenWaitUntil(waitFor(helper, level, near, () -> loaded(level, near), "The town's chunks are not loaded yet", () -> { }))
                .thenExecute(() -> keeping(fake, level, near, true, () -> sealing(fake, level, column)))
                .thenSucceed();
    }

    /** A world's files read as the game reads them when the world opens: a data storage of their own. */
    private static SavedDataStorage storage(MinecraftServer server, Path world) {
        return new SavedDataStorage(world.resolve(LevelResource.DATA.id()), server.getFixerUpper(), server.registryAccess());
    }

    /** The hub of a world's files as the world opens, joined to its town: sealed, frozen or refused. */
    private static HubData reopen(MinecraftServer server, Path world) {
        var hub = HubData.open(storage(server, world), world, TownSeal.seed(server));
        check(hub != null, "No hub.dat in " + world);
        return hub;
    }

    /** A copy of the world as a whole, of the files the town reads: level.dat and data/aresos. */
    private static Path copy(Path world, Path to) throws IOException {
        var data = to.resolve("data").resolve("aresos");
        Files.createDirectories(data);
        Files.copy(world.resolve("level.dat"), to.resolve("level.dat"));
        try (var files = Files.list(world.resolve("data").resolve("aresos"))) {
            for (var file : files.toList()) Files.copy(file, data.resolve(file.getFileName()));
        }
        return to;
    }

    /** The game opens a copied world: it writes level.dat before any server runs on it, as Minecraft.doWorldLoad does. */
    private static void opened(MinecraftServer server, Path copies, String name) throws IOException {
        try (var access = LevelStorageSource.createDefault(copies).createAccess(name)) {
            access.saveDataTag(server.getWorldData());
        }
    }

    /** An older mod or plain Minecraft saves the world: level.dat with another LastPlayed and no seal; town.dat as it was. */
    private static void olderModSaves(LevelStorageSource.LevelStorageAccess access, long lastPlayed) throws IOException {
        var data = access.getUnfixedDataTag(false);
        access.saveLevelData(data.set("LastPlayed", data.createLong(lastPlayed)));
    }

    /** Rewrites a world's town.dat on disk, its records as the game saved them ("data", "logos"). */
    private static void rewrite(Path world, java.util.function.Consumer<net.minecraft.nbt.ListTag> logos) throws IOException {
        var file = HubData.townFile(world);
        var saved = NbtIo.readCompressed(file, net.minecraft.nbt.NbtAccounter.uncompressedQuota());
        var list = saved.getCompoundOrEmpty("data").getListOrEmpty("logos");
        check(!list.isEmpty(), "Fixture: no logos in " + file);
        logos.accept(list);
        NbtIo.writeCompressed(saved, file);
    }

    /** The trigger zones of this test's apps. */
    private static List<AppZone> zones(MinecraftServer server) {
        return ZoneData.get(server).zones().stream().filter(zone -> zone.app().startsWith("seal-")).toList();
    }

    private static final String FREEZE = "This world was opened without the town's records since its last visit, so the town builds and removes nothing. ";

    private static void sealing(Fake fake, ServerLevel level, BlockPos column) throws IOException {
        var server = level.getServer();
        fake.previous = HubData.get(server);
        BlockPos home = new BlockPos(column.getX(), level.getHeight(Heightmap.Types.WORLD_SURFACE, column.getX(), column.getZ()), column.getZ());
        check(level.getBlockState(home.below()).is(Blocks.GRASS_BLOCK) && level.getBlockState(home).isAir(), "Fixture: no grass surface at " + home);
        fake.home = home;
        fake.clearZones(server);
        HubData hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
        HubData.store(server, hub);
        // Day one: Chrome alone; Discord joins My apps after the first save.
        fake.apps.addAll(List.of(app("seal-chrome", "Chrome", "chrome", AppGroup.INTERNET, true, true),
                app("seal-discord", "Discord", "discord", AppGroup.INTERNET, false, false)));
        // N1L0: Mail's place after trust, as his block in Discord's old logo keeps N0R0 (39b: allListed found it).
        fake.listed = withinTown(hub, fake.get("seal-chrome"), fake.ring, "N0L0", "N0R0", "N1L0");
        fake.pass(server);
        check(place(server, "seal-chrome").equals("N0L0") && hub.logos().size() == 1, "Day one: " + hub.logos());
        Path world = server.getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize();
        long seed = TownSeal.seed(server);
        Path copies = Files.createTempDirectory(world.getParent(), "aresos-town-seal");
        BlockPos his = null;
        boolean done = false;
        try {
            // The town.dat of a save with Chrome alone: the earlier file that review fixes 2 puts back.
            server.saveAllChunks(true, true, true);
            byte[] chromeOnly = Files.readAllBytes(HubData.townFile(world));
            fake.change("seal-discord", app -> app.withMine(true));
            fake.pass(server);
            check(place(server, "seal-discord").equals("N0R0"), "Discord joined: " + hub.logos());

            // A normal save writes level.dat, the seal and town.dat together; the world read again is sealed.
            server.saveAllChunks(true, true, true);
            var seal = TownSeal.read(world).orElseThrow(() -> new AssertionError("No seal after a save"));
            check(TownSeal.lastPlayed(world).equals(OptionalLong.of(seal.lastPlayed())) && seal.seed() == seed, "The seal " + seal + " for " + TownSeal.lastPlayed(world));
            var reopened = reopen(server, world);
            check(reopened.refusal().isEmpty() && !reopened.frozen() && reopened.logos().equals(hub.logos()), "Read again after a save: " + reopened.logos());
            byte[] backup = Files.readAllBytes(HubData.townFile(world));

            // A whole-world copy, opened in the game: the game writes level.dat first, the seal follows it.
            var copy = copy(world, copies.resolve("copy"));
            opened(server, copies, "copy");
            check(TownSeal.holding(copy).isPresent(), "The copy's seal was not carried to its new level.dat");
            var copied = reopen(server, copy);
            check(copied.refusal().isEmpty() && !copied.frozen() && copied.logos().equals(hub.logos()), "A whole-world copy: " + copied.logos());

            // Review fixes 2, point 1: the earlier town.dat (Chrome alone) put back while Discord's logo stands. The town
            // cannot tell Discord from a new app, so the whole town is frozen: a pass builds no second Discord logo and
            // takes nothing down, and Discord's blocks, sign and zone stay as they are.
            var subset = copy(world, copies.resolve("subset"));
            Files.write(HubData.townFile(subset), chromeOnly);
            var restored = reopen(server, subset);
            check(restored.refusal().isEmpty() && restored.frozen() && restored.logos().size() == 1 && restored.logo("seal-discord").isEmpty(),
                    "A subset restored: frozen " + restored.frozen() + ", " + restored.logos());
            var discordSign = hub.logo("seal-discord").orElseThrow().gate().sign().orElseThrow();
            var discordText = text(level, discordSign);
            var zonesBefore = zones(server);
            var area = snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2));
            // Package 39, point 4: the frozen town's one logo is of the older converter, and is not drawn again either.
            older(restored, "seal-chrome");
            HubData.store(server, restored);
            check(TownKeeper.notice(server).equals(Optional.of(FREEZE + "Look over its logo, then type /aresos hub trust.")), "The freeze's line: " + TownKeeper.notice(server));
            var subsetPass = fake.pass(server);
            check(subsetPass.lines().isEmpty() && !subsetPass.pending() && restored.logos().size() == 1 && snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2)).equals(area)
                    && restored.logo("seal-chrome").orElseThrow().converter() == GatePicture.CONVERTER - 1
                    && zones(server).equals(zonesBefore) && level.getEntity(discordSign) instanceof Display.TextDisplay && text(level, discordSign).equals(discordText),
                    "A subset restored changed something: " + subsetPass.lines() + " " + restored.logos());
            HubData.store(server, hub);

            // Review fixes 1, step B, point 7: the town goes on from the records read back from the saved files. A pass
            // on them builds nothing twice and says nothing; a renewal takes the old logo down by its reloaded sign and
            // zone IDs, so one sign and one zone stand for it afterwards.
            HubData.store(server, reopened);
            hub = reopened;
            var inStep = fake.pass(server);
            check(inStep.lines().isEmpty() && HubData.get(server) == reopened && reopened.logos().size() == 2 && zones(server).equals(zonesBefore),
                    "A pass on the records read back: " + inStep.lines());
            var oldChrome = reopened.logo("seal-chrome").orElseThrow();
            fake.pictures.put("seal-chrome", picture(0xff2d8f2d));
            var renewedChrome = fake.pass(server);
            var newChrome = reopened.logo("seal-chrome").orElseThrow();
            check(renewedChrome.lines().equals(List.of("The logo of Chrome was renewed.")) && newChrome.gate().sign().equals(oldChrome.gate().sign())
                    && level.getEntity(newChrome.gate().sign().orElseThrow()) instanceof Display.TextDisplay
                    && ZoneData.get(server).zones().stream().filter(zone -> zone.app().equals("seal-chrome")).map(AppZone::id).toList().equals(List.of(newChrome.zone())),
                    "Renewed from the records read back: " + renewedChrome.lines());
            // Saved again, so the files hold the town as it stands for what follows.
            server.saveAllChunks(true, true, true);

            // hub.dat of another home beside this town.dat: refused, kept as it is, and the town does nothing.
            var other = copy(world, copies.resolve("other"));
            var elsewhere = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home.east(64)), hub.fixed());
            var file = new net.minecraft.nbt.CompoundTag();
            file.put("data", HubData.CODEC.encodeStart(NbtOps.INSTANCE, elsewhere).getOrThrow());
            NbtIo.writeCompressed(NbtUtils.addCurrentDataVersion(file), other.resolve("data").resolve("aresos").resolve("hub.dat"));
            byte[] town = Files.readAllBytes(HubData.townFile(other));
            var otherStorage = storage(server, other);
            var refused = HubData.open(otherStorage, other, seed);
            check(refused.refusal().orElse("").startsWith("it was saved for a home at ") && refused.logos().isEmpty(), "Another home: " + refused.refusal());
            otherStorage.saveAndJoin();
            check(Arrays.equals(town, Files.readAllBytes(HubData.townFile(other))), "A town.dat of another home was written over");
            // ... an unreadable one ...
            var broken = copy(world, copies.resolve("broken"));
            Files.write(HubData.townFile(broken), new byte[] {1, 2, 3});
            var brokenStorage = storage(server, broken);
            check(HubData.open(brokenStorage, broken, seed).refusal().equals(Optional.of("it cannot be read")), "An unreadable town.dat");
            brokenStorage.saveAndJoin();
            check(Arrays.equals(new byte[] {1, 2, 3}, Files.readAllBytes(HubData.townFile(broken))), "An unreadable town.dat was written over");
            // ... and one whose records overlap (a logo recorded twice), written to disk and opened (review fixes 2).
            var overlapping = copy(world, copies.resolve("overlapping"));
            rewrite(overlapping, logos -> logos.add(logos.getFirst().copy()));
            byte[] overlap = Files.readAllBytes(HubData.townFile(overlapping));
            var overlapStorage = storage(server, overlapping);
            var twice = HubData.open(overlapStorage, overlapping, seed);
            check(twice.refusal().orElse("").startsWith("two logos are recorded for seal-") && twice.logos().isEmpty(), "Overlapping records on disk: " + twice.refusal());
            overlapStorage.saveAndJoin();
            check(Arrays.equals(overlap, Files.readAllBytes(HubData.townFile(overlapping))), "A town.dat with overlapping records was written over");
            HubData.store(server, refused);
            area = snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2));
            fake.change("seal-discord", app -> app.withMine(false));
            var nothing = fake.pass(server);
            check(nothing.lines().isEmpty() && !nothing.pending() && snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2)).equals(area),
                    "A refused town changed something: " + nothing.lines());
            var notice = TownKeeper.notice(server).orElse("");
            check(notice.startsWith("The town's file " + HubData.townFile(world) + " does not fit this world (it was saved for a home at ")
                    && notice.endsWith("To start the town afresh, close the world and move that file out of the world's folder."), "The refusal's line: " + notice);
            fake.change("seal-discord", app -> app.withMine(true));
            HubData.store(server, hub);

            // The review's scenario. He takes a block of Discord's logo away and builds his own of the same block there;
            // this mod lets go of it at once, an older mod (packages 32 to 35) does not know town.dat and saves the world
            // without the seal.
            var recorded = hub.logo("seal-discord").orElseThrow().gate().placed().getFirst();
            his = recorded.pos();
            level.setBlockAndUpdate(his, Blocks.AIR.defaultBlockState());
            level.setBlockAndUpdate(his, Placing.state(recorded.block()));
            check(!hub.holds(level, his), "His block is still the town's");
            var access = ((dev.aresos.mixin.ServerStorageAccess)server).aresos$storageSource();
            olderModSaves(access, seal.lastPlayed() + 1);
            var older = reopen(server, world);
            check(older.frozen() && older.logo("seal-discord").orElseThrow().gate().placed().contains(recorded), "The older mod's world: frozen " + older.frozen());
            HubData.store(server, older);
            var freeze = FREEZE + "Look over its 2 logos, then type /aresos hub trust.";
            check(TownKeeper.notice(server).equals(Optional.of(freeze)), "The freeze's line: " + TownKeeper.notice(server));

            // Frozen, the town changes nothing in the world for any app (review fixes 2, point 2): Discord leaves, Chrome
            // gets a new name and picture, and Mail is new. Nothing comes down, nothing is renewed, Mail gets no logo,
            // no road is paved and his block stays.
            var logos = older.logos();
            zonesBefore = zones(server);
            area = snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2));
            fake.change("seal-discord", app -> app.withMine(false));
            fake.change("seal-chrome", app -> app("seal-chrome", "Chrome Browser", "chrome", AppGroup.INTERNET, true, true).withSpot(app.place(), app.group()));
            fake.pictures.put("seal-chrome", picture(0xff8f2d2d));
            fake.apps.add(app("seal-mail", "Mail", "mail", AppGroup.INTERNET, false, true));
            var frozen = fake.pass(server);
            check(frozen.lines().isEmpty() && !frozen.pending() && frozen.pictures().isEmpty() && older.logos().equals(logos) && place(server, "seal-mail").equals("none")
                    && zones(server).equals(zonesBefore) && snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2)).equals(area),
                    "A frozen town changed something: " + frozen.lines() + " " + older.logos());
            // hub rebuild refuses with the freeze's line.
            var rebuilt = fake.keeper.rebuild(server, new TownKeeper.Programs(fake.apps, true), app -> Optional.of(fake.pictures.getOrDefault(app.id(), fake.ring)), spots -> { });
            check(rebuilt.lines().equals(List.of(freeze)) && older.logos().equals(logos) && snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2)).equals(area),
                    "A rebuild while frozen: " + rebuilt.lines());

            // /aresos hub trust from a source that is not the host is refused where it is parsed: the server's own
            // source, and a player who is not the host (the test server is no singleplayer game, so it has no host).
            var guest = new net.minecraft.server.level.ServerPlayer(server, level, new com.mojang.authlib.GameProfile(java.util.UUID.randomUUID(), "Guest"),
                    net.minecraft.server.level.ClientInformation.createDefault());
            for (var source : List.of(server.createCommandSourceStack(), server.createCommandSourceStack().withEntity(guest))) {
                check(!dev.aresos.hub.HubCommands.hub().build().canUse(source), "hub's requirement let a source that is not the host through");
                boolean ran;
                try {
                    server.getCommands().getDispatcher().execute("aresos hub trust", source);
                    ran = true;
                } catch (com.mojang.brigadier.exceptions.CommandSyntaxException notParsed) {
                    ran = false;
                }
                check(!ran && HubData.get(server).frozen(), "hub trust ran for a source that is not the host");
            }

            // Saved and opened again without trust: still frozen, the seal was not renewed.
            var sealBefore = Files.readAllBytes(TownSeal.file(world));
            server.saveAllChunks(true, true, true);
            check(Arrays.equals(sealBefore, Files.readAllBytes(TownSeal.file(world))) && reopen(server, world).frozen(), "A save while frozen sealed the town");

            // An empty town.dat put back while the logos stand: frozen too, nothing is built, and a save does not seal it.
            var emptied = copy(world, copies.resolve("emptied"));
            rewrite(emptied, net.minecraft.nbt.ListTag::clear);
            var empty = reopen(server, emptied);
            check(empty.refusal().isEmpty() && empty.frozen() && empty.logos().isEmpty(), "An empty town.dat restored: frozen " + empty.frozen());
            HubData.store(server, empty);
            check(TownKeeper.notice(server).equals(Optional.of(FREEZE + "Its records hold no logo: look the town over, then type /aresos hub trust.")),
                    "The freeze's line with no logo: " + TownKeeper.notice(server));
            var emptyPass = fake.pass(server);
            check(emptyPass.lines().isEmpty() && empty.logos().isEmpty() && zones(server).equals(zonesBefore) && snapshot(level, home.offset(-40, -2, -45), home.offset(40, 16, 2)).equals(area),
                    "An empty town.dat restored built something: " + emptyPass.lines());
            server.saveAllChunks(true, true, true);
            var savedEmpty = reopen(server, world);
            check(Arrays.equals(sealBefore, Files.readAllBytes(TownSeal.file(world))) && savedEmpty.frozen() && savedEmpty.logos().isEmpty(), "A save sealed the empty town.dat");
            HubData.store(server, older);

            // He looks the logos over (the block he wants to keep, he changes: it is his) and trusts the records. The
            // pass runs: Discord stays with his edit, Chrome is renewed and Mail gets a logo.
            level.setBlockAndUpdate(his, Blocks.DIAMOND_BLOCK.defaultBlockState());
            check(TownKeeper.trust(server).equals(Optional.of("The town trusts its records again and keeps their 2 logos in step with your apps."
                    + " The town checks each recorded entrance for your changes before drawing. An app missing from the records may get another logo."))
                    && !HubData.get(server).frozen() && TownKeeper.trust(server).isEmpty() && TownKeeper.notice(server).isEmpty(), "Trust");
            var trusted = fake.pass(server);
            check(trusted.lines().containsAll(List.of("The logo of Discord stays because you built on it. Use /aresos hub clear seal-discord to take it down.", "The logo of Chrome Browser was renewed."))
                    && trusted.lines().stream().anyMatch(line -> line.startsWith("Mail ")), "After trust: " + trusted.lines());
            check(level.getBlockState(his).is(Blocks.DIAMOND_BLOCK) && place(server, "seal-discord").equals("N0R0") && !place(server, "seal-mail").equals("none"),
                    "His diamond, Discord's logo or Mail's: " + place(server, "seal-mail"));
            // The next save renews the seal.
            server.saveAllChunks(true, true, true);
            check(!reopen(server, world).frozen() && reopen(server, world).logos().size() == 3, "The seal was not renewed after trust");

            // Package 39's renewal waits for trust too (39b, 39's review N5): an older mod saves the world once more, and
            // Chrome's logo is recorded as drawn by converter 1, its only change. Frozen, the town leaves it as it is;
            // after /aresos hub trust the next pass draws it again where it stands.
            olderModSaves(access, TownSeal.lastPlayed(world).orElseThrow() + 1);
            var drawnBefore = reopen(server, world);
            check(drawnBefore.frozen() && drawnBefore.logos().size() == 3, "Fixture: the world an older mod saved again: frozen " + drawnBefore.frozen());
            older(drawnBefore, "seal-chrome");
            HubData.store(server, drawnBefore);
            var waits = fake.pass(server);
            check(waits.lines().isEmpty() && drawnBefore.logo("seal-chrome").orElseThrow().converter() == GatePicture.CONVERTER - 1,
                    "A frozen town drew a logo of converter 1 again: " + waits.lines());
            check(TownKeeper.trust(server).isPresent() && !drawnBefore.frozen(), "Trust after the older mod's second save");
            var drawn = fake.pass(server);
            var chromeNow = drawnBefore.logo("seal-chrome").orElseThrow();
            check(drawn.lines().equals(List.of("The logo of Chrome Browser was renewed.")) && chromeNow.converter() == GatePicture.CONVERTER
                    && chromeNow.place().equals("N0L0"), "After trust, the logo of converter 1: " + drawn.lines() + " " + chromeNow);
            desktopMarkerPausesRenewal(fake, level, world, chromeNow);
            server.saveAllChunks(true, true, true);

            // town.dat restored from the backup taken after the first save, into a copy of this world: unsealed.
            var fromBackup = copy(world, copies.resolve("restored"));
            Files.write(HubData.townFile(fromBackup), backup);
            var backedUp = reopen(server, fromBackup);
            check(backedUp.refusal().isEmpty() && backedUp.frozen() && backedUp.logo("seal-discord").isPresent(), "A town.dat from a backup: frozen " + backedUp.frozen());
            // town.dat moved out of the world's folder (to start afresh, review fixes 2, point 5): the seal still names
            // logos, so the town is frozen once more and asks for trust.
            var movedAway = copy(world, copies.resolve("moved"));
            Files.delete(HubData.townFile(movedAway));
            var withoutFile = reopen(server, movedAway);
            check(withoutFile.refusal().isEmpty() && withoutFile.frozen() && withoutFile.logos().isEmpty(), "town.dat moved away: frozen " + withoutFile.frozen());

            // Restore the retained cells, then explicitly redraw before the apps leave.
            fake.change("seal-discord", app -> app.withMine(true));
            level.setBlockAndUpdate(his, Placing.state(recorded.block()));
            var present = HubData.get(server);
            var chromePlan = Town.plan(present, fake.get("seal-chrome"), Place.parse("N0L0").orElseThrow(), fake.pictures.get("seal-chrome"));
            for (var entry : chromePlan.blocks().entrySet()) if (level.getBlockState(entry.getKey()).isAir())
                level.setBlockAndUpdate(entry.getKey(), block(entry.getValue()));
            fake.keeper.rebuild(server, new TownKeeper.Programs(fake.apps, true), app -> Optional.of(fake.pictures.getOrDefault(app.id(), fake.ring)), spots -> {});
            // The end: everything leaves. A town with no logos and no seal needs no trust, nor one whose seal shows an
            // empty town of this home after an older mod saved the world.
            fake.apps.replaceAll(app -> app.withMine(false));
            fake.pass(server);
            check(HubData.get(server).logos().isEmpty() && !fake.zoneLeft(server), "Taking the town down");
            server.saveAllChunks(true, true, true);
            var noSeal = copy(world, copies.resolve("empty"));
            Files.delete(TownSeal.file(noSeal));
            check(!reopen(server, noSeal).frozen() && reopen(server, noSeal).refusal().isEmpty(), "A town with no logos was not taken as its own");
            copy(world, copies.resolve("older"));
            try (var olderAccess = LevelStorageSource.createDefault(copies).createAccess("older")) {
                olderModSaves(olderAccess, TownSeal.lastPlayed(world).orElseThrow() + 1);
            }
            check(TownSeal.holding(copies.resolve("older")).isEmpty() && !reopen(server, copies.resolve("older")).frozen(), "An empty town saved by an older mod was frozen");
            allListed(fake.stood, fake.listed);
            done = true;
        } finally {
            if (his != null) level.setBlockAndUpdate(his, Blocks.AIR.defaultBlockState());
            try (var paths = Files.walk(copies)) {
                for (var path : paths.sorted(java.util.Comparator.reverseOrder()).toList()) Files.deleteIfExists(path);
            }
            // This test saves the world on purpose, and a failed check stops the test server without its last save. So
            // a failed run must not leave its town in the saved files: every later town of the kept test world would be
            // refused (a town.dat of another home with logos). Its records go (its blocks stay on its own ground, as
            // any failed run's do), the previous hub comes back, and the world is saved once more.
            if (!done) {
                var current = HubData.get(server);
                if (current != null) for (var logo : current.logos()) current.remove(logo.app());
                fake.clearZones(server);
                if (fake.previous != null) HubData.store(server, fake.previous);
                server.saveAllChunks(true, true, true);
            }
        }
    }

    /** Package 327 review 1: a disabled save keeps a converter-2 gate, including an opening mined in it. */
    private static void desktopMarkerPausesRenewal(Fake fake, ServerLevel level, Path world, HubData.Logo chrome) {
        var server = level.getServer();
        var hub = HubData.get(server);
        hub.remove(chrome.app());
        hub.add(new HubData.Logo(chrome.app(), chrome.place(), chrome.picture(), 2, chrome.name(), chrome.shortName(),
                chrome.zone(), chrome.gate()));
        DesktopWorld.setEnabled(server, false);
        var plan = Town.plan(hub, fake.get(chrome.app()), Place.parse(chrome.place()).orElseThrow(), fake.ring);
        var opening = plan.blocks().keySet().stream().filter(pos -> pos.getY() == hub.home().pos().getY() + 6).findFirst().orElseThrow();
        var panel = level.getBlockState(opening);
        check(!panel.isAir(), "Fixture: the version-2 gate has no panel to mine");
        level.setBlockAndUpdate(opening, Blocks.AIR.defaultBlockState());
        check(level.getBlockState(opening).isAir(), "Fixture: the gate panel was not removed");
        // Mining drops ownership of the panel, so preserve the record as saved after mining.
        var versionTwo = hub.logo(chrome.app()).orElseThrow();
        check(versionTwo.converter() == 2, "Fixture: the gate is not from converter 2");
        var blocks = new HashMap<BlockPos, BlockState>();
        chrome.gate().placed().forEach(block -> blocks.put(block.pos(), level.getBlockState(block.pos())));

        server.saveAllChunks(true, true, true);
        var loaded = reopen(server, world);
        check(!loaded.frozen() && loaded.refusal().isEmpty() && loaded.logo(chrome.app()).orElseThrow().equals(versionTwo),
                "Fixture: the saved version-2 gate did not load as an active town record");
        HubData.store(server, loaded);
        var disabled = fake.pass(server);
        check(disabled.lines().isEmpty() && !disabled.pending() && disabled.pictures().isEmpty(), "The keeper ran with desktop mode off: " + disabled);
        check(loaded.logo(chrome.app()).orElseThrow().equals(versionTwo), "Desktop mode off: the gate record changed");
        for (var block : blocks.entrySet())
            check(level.getBlockState(block.getKey()).equals(block.getValue()), "Desktop mode off: the gate changed at " + block.getKey());

        DesktopWorld.setEnabled(server, true);
        var enabled = fake.pass(server);
        var renewed = loaded.logo(chrome.app()).orElseThrow();
        check(enabled.lines().equals(List.of("The logo of " + chrome.name() + " was renewed."))
                && renewed.converter() == GatePicture.CONVERTER && renewed.place().equals(chrome.place()), "Desktop mode on: " + enabled.lines());
        check(level.getBlockState(opening).isAir() && !loaded.holds(level, opening), "Desktop mode on: the renewed gate filled his opening");
    }

    /** A test may finish with an edited entrance. Release its own gate and records before the next fixture. */
    private static void dismantleFixture(ServerLevel level, HubData hub, HubData.Logo logo) throws IOException {
        GateBuilder.takeDown(level, logo.gate(), hub.sign(logo).orElseThrow());
        ZoneData.get(level.getServer()).remove(zone -> hub.made(logo, zone));
        hub.remove(logo.app());
    }

    private static GatePicture twoColours() {
        var cells = new String[HubLayout.SIZE * HubLayout.SIZE];
        for (int i = 0; i < cells.length; i++)
            cells[i] = i % HubLayout.SIZE < 6 ? "orange_wool" : "cyan_concrete";
        return GatePicture.ofBlocks(cells, HubLayout.SIZE);
    }

    private static void checkMat(ServerLevel level, GatePlan plan, String left, String right) {
        for (int depth = -2; depth < 2; depth++) {
            check(level.getBlockState(plan.at(depth, 5, -1)).equals(block(left)), "Wrong left mat block at depth " + depth);
            check(level.getBlockState(plan.at(depth, 6, -1)).equals(block(right)), "Wrong right mat block at depth " + depth);
        }
    }

    /** Release 29 stored its own block IDs and dropped entries that the owner changed. Ground stayed recorded. */
    private static void release29(ServerLevel level, HubData hub, AppDefinition app, GatePicture picture,
                                  Map<BlockPos, BlockState> edits) {
        var logo = hub.logo(app.id()).orElseThrow();
        var place = Place.parse(logo.place()).orElseThrow();
        var plan = Town.plan(hub, app, place, picture);
        var legacyBlocks = new HashMap<BlockPos, String>();
        logo.gate().placed().forEach(cell -> legacyBlocks.put(cell.pos(), cell.block()));
        for (int u = 5; u <= 6; u++) for (int v = 0; v < 3; v++)
            legacyBlocks.put(plan.at(2, u, v), "minecraft:black_concrete");
        logo.gate().ground().forEach(cell -> legacyBlocks.put(cell.pos(), place.group().concrete()));
        hub.remove(logo.app());
        legacyBlocks.forEach((pos, id) -> {
            if (!Placing.still(level.getBlockState(pos), id)) level.setBlockAndUpdate(pos, Placing.state(id));
        });
        edits.forEach((pos, state) -> {
            level.setBlockAndUpdate(pos, state);
            legacyBlocks.remove(pos);
        });
        var placed = legacyBlocks.entrySet().stream().map(cell -> new AppZone.Placed(cell.getKey(), cell.getValue())).toList();
        var gate = new AppZone.Gate(placed, logo.gate().ground(), logo.gate().sign(), logo.gate().grass());
        var face = new StringBuilder().append(picture.size());
        for (int v = 0; v < picture.size(); v++) for (int u = 0; u < picture.size(); u++)
            face.append(',').append(java.util.Objects.toString(picture.at(u, v), ""));
        var legacy = new HubData.Logo(logo.app(), logo.place(),
                com.google.common.hash.Hashing.sha256().hashString(face, java.nio.charset.StandardCharsets.UTF_8).toString(),
                3, logo.name(), logo.shortName(), logo.zone(), gate);
        // Release 30 used the same field set as release 29.
        var saved = RELEASE_30_LOGO.encodeStart(NbtOps.INSTANCE, legacy).getOrThrow();
        hub.add(HubData.Logo.CODEC.parse(NbtOps.INSTANCE, saved).getOrThrow());
    }

    @GameTest(environment = "aresos-test:entrance_colours_legacy", maxTicks = MAX_TICKS)
    public void entranceColoursRedrawAroundRelease29Edits(GameTestHelper helper) {
        inTown(helper, 48600, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var picture = twoColours();
            fake.pictures.put("recolour-edits-0", picture);
            var hub = commandTown(level, home, fake, "recolour-edits-", "N0L0");
            var app = fake.apps.getFirst();
            var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), picture);
            var back = plan.at(2, 5, 0);
            var left = plan.at(-2, 5, -1);
            var right = plan.at(-2, 6, -1);
            var matching = plan.at(2, 6, 1);
            var edits = Map.of(back, block("purple_concrete"), left, Blocks.DIRT.defaultBlockState(), matching, block("cyan_concrete"));
            try {
                release29(level, hub, app, picture, edits);
                var legacy = hub.logo(app.id()).orElseThrow();
                check(legacy.his().isEmpty() && legacy.gate().ground().size() == 8,
                        "The release 29 record has the wrong ownership or ground fields");
                check(legacy.gate().placed().stream().noneMatch(cell -> edits.containsKey(cell.pos())), "An edit is still in release 29's placed list");
                check(legacy.gate().placed().contains(new AppZone.Placed(right, "minecraft:light_blue_concrete"))
                        && legacy.gate().placed().contains(new AppZone.Placed(plan.at(2, 6, 0), "minecraft:black_concrete")),
                        "An untouched fixed cell has the wrong release 29 block ID");

                fake.pass(server);
                var redrawn = hub.logo(app.id()).orElseThrow();
                check(level.getBlockState(back).equals(edits.get(back)) && level.getBlockState(left).equals(edits.get(left)),
                        "Redraw lost an edited fixed cell");
                check(level.getBlockState(right).equals(block("cyan_concrete"))
                        && level.getBlockState(plan.at(2, 5, 1)).equals(block("orange_wool")),
                        "Redraw kept the old block in an untouched fixed cell");
                check(redrawn.converter() == 4 && redrawn.zone().equals(legacy.zone()) && redrawn.place().equals(legacy.place()),
                        "The edited release 29 entrance did not redraw in place with converter 4");
                check(Set.copyOf(redrawn.his().orElseThrow()).equals(Set.of(back, left))
                        && hub.holds(level, matching) && !hub.holds(level, back) && !hub.holds(level, left),
                        "Wrong ownership after redrawing fixed cells");
                var before = plan.entranceCells().stream().collect(java.util.stream.Collectors.toMap(pos -> pos, level::getBlockState));
                var second = fake.pass(server);
                check(second.lines().isEmpty() && hub.logo(app.id()).orElseThrow().equals(redrawn)
                        && before.entrySet().stream().allMatch(cell -> level.getBlockState(cell.getKey()).equals(cell.getValue())),
                        "A second pass changed the redrawn entrance");
            } finally {
                // Let the existing removal restore the ground even when the assertion stopped the pass.
                finishCommandTown(level, hub);
                level.setBlockAndUpdate(back, Blocks.AIR.defaultBlockState());
                level.setBlockAndUpdate(matching, Blocks.AIR.defaultBlockState());
                level.setBlockAndUpdate(left, Blocks.GRASS_BLOCK.defaultBlockState());
                server.saveEverything(true, true, true);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_colours_clean", maxTicks = MAX_TICKS)
    public void entranceColoursRedrawCleanTownExactlyLikeFirstBuild(GameTestHelper helper) {
        inTown(helper, 49000, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var picture = twoColours();
            for (int i = 0; i < 2; i++) fake.pictures.put("recolour-clean-" + i, picture);
            var hub = commandTown(level, home, fake, "recolour-clean-", "N0L0", "N0R0");
            try {
                var plans = fake.apps.stream().map(app -> Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), picture)).toList();
                var from = home.offset(-16, -1, -24);
                var to = home.offset(16, 11, 0);
                var fresh = snapshot(level, from, to);
                var recorded = hub.logos().stream().collect(java.util.stream.Collectors.toMap(HubData.Logo::app,
                        logo -> Set.copyOf(logo.gate().placed())));
                for (var app : fake.apps) release29(level, hub, app, picture, Map.of());
                for (var plan : plans) {
                    checkMat(level, plan, "light_blue_concrete", "light_blue_concrete");
                    check(level.getBlockState(plan.at(2, 5, 0)).equals(block("black_concrete")), "Release 29 back was not black");
                }
                fake.pass(server);
                check(snapshot(level, from, to).equals(fresh), "An untouched release 29 town differs from a fresh build");
                for (var plan : plans) {
                    checkMat(level, plan, "orange_concrete", "cyan_concrete");
                    for (int v = 0; v < 3; v++) {
                        check(level.getBlockState(plan.at(2, 5, v)).equals(block("orange_wool")), "Wrong left back");
                        check(level.getBlockState(plan.at(2, 6, v)).equals(block("cyan_concrete")), "Wrong right back");
                    }
                }
                for (var logo : hub.logos()) {
                    check(logo.converter() == 4 && logo.picture().equals(picture.hash()) && logo.his().orElseThrow().isEmpty()
                            && Set.copyOf(logo.gate().placed()).equals(recorded.get(logo.app())), "An untouched gate acquired different ownership");
                }
                check(paved(level, hub, AppGroup.INTERNET, 20), "The road lost its group colour");
            } finally {
                finishCommandTown(level, hub);
            }
        });
    }

    /** Exercise the keeper with the field set release 29 wrote, including absent placed entries. */
    @GameTest(environment = "aresos-test:entrance_redraw", maxTicks = MAX_TICKS)
    public void thePictureChangesAroundTheOldEntrance(GameTestHelper helper) {
        inTown(helper, 39200, new BlockPos(-60, 0, -60), new BlockPos(60, 0, 60), false, (level, home) -> {
            var server = level.getServer();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var fake = new Fake();
            var edits = new HashMap<BlockPos, BlockState>();
            var places = List.of("N1R0", "N1L1", "N1R1", "S1R1", "S1R0", "S1L1", "E0R0");
            for (var name : places) {
                var place = Place.parse(name).orElseThrow();
                fake.apps.add(app("edited-" + name.toLowerCase(java.util.Locale.ROOT), "Gate " + name, null, place.group(), false, true)
                        .withSpot(name, place.group().key()));
            }
            fake.pass(server);
            for (int i = 0; i < fake.apps.size(); i++) {
                var app = fake.apps.get(i);
                var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
                var accent = List.of("red_concrete", "blue_concrete", "cyan_concrete", "white_concrete",
                        "black_concrete", "black_concrete", "black_concrete").get(i);
                for (var pos : plan.doormat())
                    edits.put(pos, i != 2 ? block(accent) : pos.getX() % 2 == 0 ? Blocks.GRASS_BLOCK.defaultBlockState() : Blocks.DIRT.defaultBlockState());
                if (i == 0 || i == 1 || i == 3) for (int u = 5; u <= 6; u++) for (int v = 0; v < 3; v++)
                    edits.put(plan.at(2, u, v), block(accent));
                if (i == 2) for (int depth = 0; depth < 3; depth++) for (int u = 5; u <= 6; u++)
                    edits.put(plan.at(depth, u, 0), block(accent));
                if (i == 6) edits.put(plan.at(-1, 0, 5), Blocks.GLASS.defaultBlockState());
            }
            // Release 29 could not record a mined picture hole. Fixed holes still have a known location.
            var last = fake.apps.getLast();
            var legacy = Town.plan(hub, last, Place.parse(last.place()).orElseThrow(), fake.ring);
            edits.put(legacy.at(2, 5, 2), Blocks.AIR.defaultBlockState());
            edits.put(legacy.lights().getFirst(), Blocks.AIR.defaultBlockState());
            var approach = legacy.at(-4, 5, 1);
            var grass = legacy.at(0, 0, -1);
            level.setBlockAndUpdate(approach, Blocks.GLASS.defaultBlockState());
            level.setBlockAndUpdate(grass, Blocks.DIRT.defaultBlockState());
            var starts = Map.copyOf(fake.apps.stream().collect(java.util.stream.Collectors.toMap(AppDefinition::id, AppDefinition::place)));
            for (var app : fake.apps) {
                var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
                var local = new HashMap<>(edits);
                local.keySet().retainAll(plan.entranceCells());
                if (app.equals(last)) local.put(legacy.at(0, 0, 6), Blocks.AIR.defaultBlockState());
                release29(level, hub, app, fake.ring, local);
            }
            for (var color : List.of("lime_concrete", "pink_concrete")) {
                if (color.equals("pink_concrete")) {
                    var loaded = HubData.get(server);
                    for (var logo : loaded.logos()) {
                        loaded.remove(logo.app());
                        loaded.add(new HubData.Logo(logo.app(), logo.place(), logo.picture(), GatePicture.CONVERTER - 1, logo.name(),
                                logo.shortName(), logo.zone(), logo.gate(), logo.his()));
                    }
                }
                var next = GatePicture.plain(color, HubLayout.SIZE);
                fake.apps.forEach(app -> fake.pictures.put(app.id(), next));
                fake.pass(server);
                for (var app : fake.apps) {
                    var logo = HubData.get(server).logo(app.id()).orElseThrow();
                    check(starts.get(app.id()).equals(logo.place()), "Rule 1 moved the edited entrance of " + app.id());
                    check(logo.converter() == GatePicture.CONVERTER && logo.picture().equals(next.hash()), "Stale picture record");
                    var plan = Town.plan(hub, app, Place.parse(logo.place()).orElseThrow(), next);
                    var expected = new HashMap<BlockPos, BlockState>();
                    plan.blocks().forEach((pos, id) -> expected.put(pos, block(id)));
                    plan.lights().forEach(pos -> expected.put(pos, Blocks.LIGHT.defaultBlockState().setValue(LightBlock.LEVEL, 15)));
                    plan.doormatBlocks().forEach((pos, name) -> expected.put(pos, block(name)));
                    var cells = new ArrayList<>(plan.doormat());
                    for (int d = -1; d <= 2; d++) for (int u = 0; u < 12; u++) for (int v = 0; v < 12; v++)
                        cells.add(plan.at(d, u, v));
                    var his = new HashSet<>(cells);
                    his.retainAll(edits.keySet());
                    check(his.equals(Entrance.inspect(level, logo, plan).edits()), "Wrong edits at " + logo.place());
                    for (var pos : cells) {
                        var state = edits.getOrDefault(pos, expected.getOrDefault(pos, Blocks.AIR.defaultBlockState()));
                        check(level.getBlockState(pos).equals(state), "Wrong entrance block at " + pos);
                        check(HubData.get(server).holds(level, pos) == (expected.containsKey(pos) && !his.contains(pos)), "Wrong ownership at " + pos);
                    }
                }
                edits.forEach((pos, state) -> check(level.getBlockState(pos).equals(state) && !HubData.get(server).holds(level, pos), "Lost an edit at " + pos));
                check(level.getBlockState(approach).is(Blocks.GLASS) && level.getBlockState(grass).is(Blocks.DIRT),
                        "Redraw disturbed the approach or restored grass under the picture");
                server.saveAllChunks(true, true, true);
                var loaded = reopen(server, server.getWorldPath(LevelResource.ROOT));
                check(!loaded.frozen() && loaded.logos().equals(HubData.get(server).logos()), "Edited entrances did not round-trip");
                HubData.store(server, loaded);
                // The next pass uses the reloaded world-local records.
            }
            var beforeFront = HubData.get(server);
            var expectedPlaces = List.of("N0L0", "N0R0", "N1L0", "S0L0", "S0R0", "S1L0", "E0L0");
            var expectedEdits = new HashMap<BlockPos, BlockState>();
            var vacated = new HashMap<BlockPos, BlockState>();
            for (int i = 0; i < fake.apps.size(); i++) {
                var app = fake.apps.get(i);
                var old = beforeFront.logo(app.id()).orElseThrow();
                var current = Town.plan(beforeFront, app, Place.parse(old.place()).orElseThrow(), fake.ring);
                var target = Town.plan(beforeFront, app, Place.parse(expectedPlaces.get(i)).orElseThrow(), fake.ring);
                var from = current.entranceCells();
                var to = target.entranceCells();
                for (var pos : Entrance.inspect(level, old, current).edits())
                    expectedEdits.put(to.get(from.indexOf(pos)), edits.get(pos));
                if (!old.place().equals(expectedPlaces.get(i))) {
                    current.entranceCells().forEach(pos -> vacated.put(pos, Blocks.AIR.defaultBlockState()));
                    old.gate().ground().forEach(ground -> vacated.put(ground.pos(), Placing.state(ground.block())));
                }
            }
            var arranged = TownMoves.front(server, fake.keeper, commandGame(fake));
            check(arranged.done(), "Front refused the seven saved entrances: " + arranged.line());
            for (int i = 0; i < fake.apps.size(); i++)
                check(place(server, fake.apps.get(i).id()).equals(expectedPlaces.get(i)), "Front put an entrance in the wrong place");
            expectedEdits.forEach((pos, state) -> check(level.getBlockState(pos).equals(state), "Front lost an entrance edit at " + pos));
            vacated.forEach((pos, state) -> check(level.getBlockState(pos).equals(state), "Front left a vacated entrance block at " + pos));
            check(level.getBlockState(approach).is(Blocks.GLASS) && level.getBlockState(grass).is(Blocks.DIRT),
                    "Front disturbed the approach or ground outside the entrance");
            finishCommandTown(level, beforeFront);
        });
    }

    /** The eight-field logo codec from release 30, exercised independently of the current reader. */
    private static final Codec<HubData.Logo> RELEASE_30_LOGO =
            RecordCodecBuilder.create(i -> i.group(
                    Codec.STRING.fieldOf("app").forGetter(HubData.Logo::app),
                    Codec.STRING.fieldOf("place").forGetter(HubData.Logo::place),
                    Codec.STRING.fieldOf("picture").forGetter(HubData.Logo::picture),
                    Codec.INT.fieldOf("converter").forGetter(HubData.Logo::converter),
                    Codec.STRING.fieldOf("name").forGetter(HubData.Logo::name),
                    Codec.STRING.optionalFieldOf("short_name").forGetter(HubData.Logo::shortName),
                    Codec.STRING.fieldOf("zone").forGetter(HubData.Logo::zone),
                    AppZone.Gate.CODEC.fieldOf("gate").forGetter(HubData.Logo::gate)).apply(i, HubData.Logo::new));

    @GameTest(environment = "aresos-test:entrance_absent", maxTicks = MAX_TICKS)
    public void anEditedEntranceKeepsItsPlaceForAnAbsentApp(GameTestHelper helper) {
        inTown(helper, 39600, (level, home) -> {
            var server = level.getServer();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var fake = new Fake();
            String id = "retained-app";
            fake.apps.add(app(id, "Retained", null, AppGroup.INTERNET, false, true));
            fake.pass(server);
            var original = hub.logo(id).orElseThrow();
            var place = Place.parse(original.place()).orElseThrow();
            var front = Town.plan(hub, fake.get(id), place, fake.ring).at(-1, 0, 1);
            level.setBlockAndUpdate(front, Blocks.GLASS.defaultBlockState());
            fake.change(id, app -> app.withSpot(null, AppGroup.GAMES.key()));
            fake.pass(server);
            check(original.place().equals(place(server, id)) && original.place().equals(fake.get(id).place()), "Rule 2 moved a decorated logo on a group change");
            var returning = fake.get(id);
            fake.change(id, app -> app.withAbsent(true));
            var uninstalled = fake.pass(server);
            check(uninstalled.lines().size() == 1 && uninstalled.lines().getFirst().contains("/aresos hub clear " + id)
                    && original.place().equals(place(server, id)), "Uninstall lost the edited entrance");
            fake.apps.clear();
            fake.apps.add(app("another-app", "Another", null, AppGroup.INTERNET, true, true));
            var absent = fake.pass(server);
            check(absent.lines().size() == 1 && absent.lines().getFirst().startsWith("Another is new."), "Repeated the absence notice for a missing record: " + absent);
            check(fake.pass(server).lines().isEmpty(), "Repeated the absence notice");
            server.saveAllChunks(true, true, true);
            var reopened = reopen(server, server.getWorldPath(LevelResource.ROOT));
            HubData.store(server, reopened);
            fake.keeper = new TownKeeper();
            check(fake.pass(server).lines().stream().anyMatch(line -> line.contains("/aresos hub clear " + id))
                    && fake.pass(server).lines().isEmpty(), "A fresh keeper did not retain the missing app across a visit");
            check(reopened.logo(id).orElseThrow().zone().equals(original.zone()) && !returning.place().equals(fake.get("another-app").place()), "Lost the absent app's doorway");
            // Release 30 decodes only its eight logo fields and fingerprints their re-encoding.
            // Save that representation on the same seal, then open it in the newer game.
            Path world = server.getWorldPath(LevelResource.ROOT);
            rewrite(world, logos -> {
                for (int i = 0; i < logos.size(); i++) {
                    var tag = logos.getCompoundOrEmpty(i);
                    var old = RELEASE_30_LOGO.parse(NbtOps.INSTANCE, tag).getOrThrow();
                    logos.set(i, RELEASE_30_LOGO.encodeStart(NbtOps.INSTANCE, old).getOrThrow());
                }
            });
            var afterRollback = reopen(server, world);
            check(afterRollback.frozen(), "The release 30 representation still fits the seal");
            HubData.store(server, afterRollback);
            check(TownKeeper.notice(server).orElseThrow().contains("/aresos hub trust") && fake.pass(server).lines().isEmpty(),
                    "A frozen town ran or did not explain trust");
            check(TownKeeper.trust(server).isPresent(), "Could not trust the old records");
            fake.pass(server);
            check(original.place().equals(place(server, id)) && level.getBlockState(front).is(Blocks.GLASS),
                    "Trust did not rediscover the absent app's edit");
            fake.apps.add(returning);
            fake.pass(server);
            check(original.place().equals(place(server, id)) && level.getBlockState(front).is(Blocks.GLASS), "Return moved his entrance");
            for (var logo : HubData.get(server).logos()) dismantleFixture(level, HubData.get(server), logo);
        });
    }

    @GameTest(environment = "aresos-test:entrance_safety", maxTicks = MAX_TICKS)
    public void aRedrawThatWouldDisturbHisBuildWaitsWithItsDoorway(GameTestHelper helper) {
        inTown(helper, 40400, (level, home) -> {
            var server = level.getServer();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var fake = new Fake();
            String id = "supported-app";
            fake.apps.add(app(id, "Supported", null, AppGroup.INTERNET, false, true));
            var solid = GatePicture.plain("blue_concrete", HubLayout.SIZE);
            fake.pictures.put(id, solid);
            fake.pass(server);
            var old = hub.logo(id).orElseThrow();
            var place = Place.parse(old.place()).orElseThrow();
            var plan = Town.plan(hub, fake.get(id), place, solid);
            var sparse = new String[HubLayout.SIZE * HubLayout.SIZE];
            sparse[0] = "red_concrete";
            fake.pictures.put(id, GatePicture.ofBlocks(sparse, HubLayout.SIZE));
            var panel = plan.at(0, 3, 5);
            var niche = plan.at(1, 5, 1);
            var facing = place.facing().getOpposite();
            for (var state : List.of(Blocks.SAND.defaultBlockState(), Blocks.WALL_TORCH.defaultBlockState()
                            .setValue(WallTorchBlock.FACING, facing),
                    Blocks.CHEST.defaultBlockState(), Blocks.OAK_WALL_SIGN.defaultBlockState()
                            .setValue(WallSignBlock.FACING, facing))) {
                var cell = state.is(Blocks.SAND) ? panel.above() : state.is(Blocks.WALL_TORCH) ? panel.relative(facing) : niche;
                level.setBlockAndUpdate(cell, state);
                var entity = level.getBlockEntity(cell);
                if (entity instanceof ChestBlockEntity chest)
                    chest.setItem(0, new ItemStack(Items.DIAMOND, 7));
                if (entity instanceof SignBlockEntity sign)
                    sign.setText(sign.getFrontText().setMessage(0, Component.literal("Keep this line")), true);
                var before = snapshot(level, home.offset(-20, -1, -24), home.offset(20, 14, -14));
                var record = hub.logo(id).orElseThrow();
                var pass = fake.pass(server);
                check(pass.pending() && pass.lines().size() == 1 && pass.lines().getFirst().contains(Placing.id(state)),
                        "Did not explain the refused redraw: " + pass);
                check(record.equals(hub.logo(id).orElseThrow()) && before.equals(snapshot(level, home.offset(-20, -1, -24), home.offset(20, 14, -14)))
                        && ZoneData.get(server).zones().stream().anyMatch(zone -> hub.made(old, zone))
                        && level.getEntity(old.gate().sign().orElseThrow()) != null, "Refusal changed the entrance");
                check(fake.pass(server).lines().isEmpty(), "Repeated the refusal");
                if (entity instanceof ChestBlockEntity chest)
                    check(level.getBlockEntity(cell) == chest && chest.getItem(0).getCount() == 7, "Lost the chest's contents");
                if (entity instanceof SignBlockEntity sign)
                    check(level.getBlockEntity(cell) == sign && sign.getFrontText().getMessage(0, false).getString().equals("Keep this line"),
                            "Lost the sign's text");
                if (entity instanceof ChestBlockEntity chest) chest.clearContent();
                level.setBlockAndUpdate(cell, state.is(Blocks.SAND) ? block("blue_concrete") : Blocks.AIR.defaultBlockState());
            }
            check(fake.pass(server).lines().equals(List.of("The logo of Supported was renewed.")) && level.getBlockState(panel).isAir(),
                    "A cleared refusal did not retry at the original place");
            dismantleFixture(level, hub, hub.logo(id).orElseThrow());
        });
    }

    @GameTest(environment = "aresos-test:entrance_crash", maxTicks = MAX_TICKS)
    public void aPartialRedrawHealsFromTheOldRecord(GameTestHelper helper) {
        inTown(helper, 40000, (level, home) -> {
            var server = level.getServer();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var fake = new Fake();
            String id = "partial-app";
            fake.apps.add(app(id, "Partial", null, AppGroup.INTERNET, false, true));
            var pixels = new String[HubLayout.SIZE * HubLayout.SIZE];
            Arrays.fill(pixels, "blue_concrete");
            pixels[6 * HubLayout.SIZE + 2] = null;
            fake.pictures.put(id, GatePicture.ofBlocks(pixels, HubLayout.SIZE));
            fake.pass(server);
            var old = hub.logo(id).orElseThrow();
            var place = Place.parse(old.place()).orElseThrow();
            Arrays.fill(pixels, "lime_concrete");
            pixels[6 * HubLayout.SIZE + 1] = null;
            var next = GatePicture.ofBlocks(pixels, HubLayout.SIZE);
            var plan = Town.plan(hub, fake.get(id), place, next);
            var done = plan.at(0, 0, 6);
            var cleared = plan.at(0, 1, 6);
            var filled = plan.at(0, 2, 6);
            var his = plan.at(-1, 1, 6);
            level.setBlockAndUpdate(his, Blocks.GLASS.defaultBlockState());
            level.setBlockAndUpdate(done, block("lime_concrete"));
            level.setBlockAndUpdate(cleared, Blocks.AIR.defaultBlockState());
            level.setBlockAndUpdate(filled, block("lime_concrete"));
            hub.remove(id);
            hub.add(old); // Simulate the old town.dat with one already-written chunk.
            fake.pictures.put(id, next);
            fake.pass(server);
            check(place.name().equals(place(server, id)) && hub.holds(level, done), "Rule 6 did not reclaim the partial drawing in place");
            check(level.getBlockState(cleared).isAir() && !hub.holds(level, cleared) && hub.holds(level, filled)
                    && Entrance.inspect(level, hub.logo(id).orElseThrow(), plan).edits().equals(Set.of(his)),
                    "Partial air or new solid mistaken for his edit");
            check(level.getBlockState(his).is(Blocks.GLASS) && !hub.holds(level, his), "Claimed his front block during recovery");
            dismantleFixture(level, hub, hub.logo(id).orElseThrow());
        });
    }

    private static void finishCommandTown(ServerLevel level, HubData hub) throws IOException {
        for (var logo : hub.logos()) dismantleFixture(level, hub, logo);
        // A command flushed the fixture while its logos stood. Leave the reused test save with the cleanup too.
        level.getServer().saveEverything(true, true, true);
    }

    private static HubData commandTown(ServerLevel level, BlockPos home, Fake fake, String prefix, String... places) throws IOException {
        var server = level.getServer();
        var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
        HubData.store(server, hub);
        fake.prefix = prefix;
        fake.clearZones(server);
        for (int i = 0; i < places.length; i++) {
            var at = Place.parse(places[i]).orElseThrow();
            fake.apps.add(app(prefix + i, "Gate " + i, null, at.group(), false, true).withSpot(at.name(), at.group().key()));
        }
        fake.pass(server);
        check(hub.logos().size() == places.length, "Command fixture failed to build every logo");
        return hub;
    }

    private static TownMoves.Game commandGame(Fake fake) {
        return new TownMoves.Game(() -> new TownMoves.Snapshot(fake.apps, new TownKeeper.Programs(List.copyOf(fake.apps), true)),
                app -> Optional.of(fake.pictures.getOrDefault(app.id(), fake.ring)), app -> { }, spots -> { }, (token, spots) -> {
                    fake.saves.add(spots);
                    spots.forEach((id, spot) -> fake.change(id, app -> app.withSpot(spot.place(), spot.group())));
                    return true;
                });
    }

    @GameTest(environment = "aresos-test:entrance_carry", maxTicks = MAX_TICKS)
    public void entranceCommandCarriesFullStatesAndHoles(GameTestHelper helper) {
        inTown(helper, 41600, new BlockPos(-60, 0, -60), new BlockPos(60, 0, 60), false, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            fake.pictures.put("carry-1", twoColours());
            var hub = commandTown(level, home, fake, "carry-", "N0L0", "E0L0");
            var a = fake.apps.getFirst();
            var b = fake.apps.getLast();
            var north = Town.plan(hub, a, Place.parse(a.place()).orElseThrow(), fake.ring);
            var east = Town.plan(hub, b, Place.parse(b.place()).orElseThrow(), fake.ring);
            var stair = Blocks.OAK_STAIRS.defaultBlockState().setValue(StairBlock.FACING, Direction.WEST).setValue(StairBlock.HALF, Half.TOP);
            level.setBlockAndUpdate(north.at(0, 0, 6), stair);
            level.setBlockAndUpdate(east.at(2, 5, 1), Blocks.AIR.defaultBlockState());
            for (var pos : north.doormat()) level.setBlockAndUpdate(pos, Blocks.DIRT.defaultBlockState());
            older(hub, a.id());
            older(hub, b.id());
            try {
                var swapped = TownMoves.swap(server, fake.keeper, commandGame(fake), a.id(), b.id());
                check(swapped.done(), "Rule 3 refused the stair and missing mat exchange: " + swapped.line());
                check(level.getBlockState(east.at(0, 0, 6)).equals(stair.setValue(StairBlock.FACING, Direction.NORTH)),
                        "The exchanged stair did not keep its half and rotate its facing");
                check(level.getBlockState(north.at(2, 5, 1)).isAir(), "The exchanged hole filled in");
                checkMat(level, north, "orange_concrete", "cyan_concrete");
                check(east.doormat().stream().allMatch(pos -> level.getBlockState(pos).is(Blocks.DIRT)), "The removed mat came back");
                var moved = TownMoves.move(server, fake.keeper, commandGame(fake), a.id(), AppGroup.SYSTEM_TOOLS);
                check(moved.done(), "Rule 3 refused to move a turned stair: " + moved.line());
                var south = Town.plan(hub, fake.get(a.id()), Place.parse("S0L0").orElseThrow(), fake.ring);
                check(level.getBlockState(south.at(0, 0, 6)).equals(stair.setValue(StairBlock.FACING, Direction.EAST)),
                        "The moved stair lost a property");
                check(east.entranceCells().stream().allMatch(pos -> pos.getY() == home.getY() - 1
                        ? level.getBlockState(pos).is(Blocks.GRASS_BLOCK) : level.getBlockState(pos).isAir()), "Vacated entrance did not restore its ground");
                check(hub.logo(a.id()).orElseThrow().his().orElseThrow().containsAll(south.doormat()), "Moved mat is missing from ownership");
            } finally {
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_clear", maxTicks = MAX_TICKS)
    public void entranceCommandClearsWantedAndAbsentApps(GameTestHelper helper) {
        inTown(helper, 42400, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "clear-", "N0L0");
            var app = fake.apps.getFirst();
            var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
            var edit = plan.at(2, 5, 1);
            try {
                var niche = plan.at(1, 5, 1);
                var wallSign = Blocks.OAK_WALL_SIGN.defaultBlockState().setValue(WallSignBlock.FACING, plan.outward().getOpposite());
                for (var state : List.of(Blocks.CHEST.defaultBlockState(), wallSign)) {
                    level.setBlockAndUpdate(niche, state);
                    var entity = level.getBlockEntity(niche);
                    if (entity instanceof ChestBlockEntity chest) chest.setItem(0, new ItemStack(Items.DIAMOND, 7));
                    if (entity instanceof SignBlockEntity sign)
                        sign.setText(sign.getFrontText().setMessage(0, Component.literal("Keep this line")), true);
                    var original = hub.logo(app.id()).orElseThrow();
                    var zones = ZoneData.get(server).zones();
                    var blocks = plan.entranceCells().stream().map(level::getBlockState).toList();
                    var saves = List.copyOf(fake.saves);
                    var clear = TownMoves.clear(server, fake.keeper, commandGame(fake), app.id());
                    var move = TownMoves.move(server, fake.keeper, commandGame(fake), app.id(), AppGroup.GAMES);
                    check(!clear.done() && clear.line().contains(Placing.id(state)) && !move.done() && move.line().contains(Placing.id(state)),
                            "A command did not name the block entity: " + clear.line() + " / " + move.line());
                    check(hub.logo(app.id()).orElseThrow().equals(original) && ZoneData.get(server).zones().equals(zones)
                            && plan.entranceCells().stream().map(level::getBlockState).toList().equals(blocks) && fake.saves.equals(saves),
                            "A refused command changed the entrance, doorway or saved place");
                    if (entity instanceof ChestBlockEntity chest) {
                        check(level.getBlockEntity(niche) == chest && chest.getItem(0).getCount() == 7, "Clear or move lost the chest's contents");
                        chest.clearContent();
                    }
                    if (entity instanceof SignBlockEntity sign)
                        check(level.getBlockEntity(niche) == sign && sign.getFrontText().getMessage(0, false).getString().equals("Keep this line"),
                                "Clear or move lost the written sign");
                    level.setBlockAndUpdate(niche, Blocks.AIR.defaultBlockState());
                }
                level.setBlockAndUpdate(edit, Blocks.GLASS.defaultBlockState());
                var cleared = TownMoves.clear(server, fake.keeper, commandGame(fake), app.id());
                check(cleared.done(), "Rule 4 could not refresh a wanted entrance: " + cleared.line());
                check(!level.getBlockState(edit).is(Blocks.GLASS) && hub.logo(app.id()).orElseThrow().his().orElseThrow().isEmpty(),
                        "The wanted logo did not get a fresh entrance");
                fake.apps.clear();
                level.setBlockAndUpdate(edit, Blocks.GLASS.defaultBlockState());
                cleared = TownMoves.clear(server, fake.keeper, commandGame(fake), app.id());
                check(cleared.done() && hub.logos().isEmpty() && !fake.zoneLeft(server) && level.getBlockState(edit).isAir(),
                        "Rule 4 did not clear the absent app: " + cleared.line());
            } finally {
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_backup", maxTicks = MAX_TICKS)
    public void entranceCommandRequiresABackupBeforeWriting(GameTestHelper helper) {
        inTown(helper, 43200, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "backup-", "N0L0", "N0R0");
            var a = fake.apps.getFirst();
            var b = fake.apps.getLast();
            var directory = TownSeal.file(server.getWorldPath(LevelResource.ROOT)).resolveSibling("entrance-snapshots");
            var saved = directory.resolveSibling("entrance-snapshots-fixture");
            Files.createDirectories(directory.getParent());
            boolean existed = Files.exists(directory);
            if (existed) Files.move(directory, saved);
            Files.createFile(directory);
            var logos = hub.logos();
            var zones = ZoneData.get(server).zones();
            var apps = List.copyOf(fake.apps);
            try {
                var result = TownMoves.swap(server, fake.keeper, commandGame(fake), a.id(), b.id());
                check(!result.done() && result.line().contains("snapshot"), "Rule 5 moved logos without a writable snapshot: " + result.line());
                check(hub.logos().equals(logos) && ZoneData.get(server).zones().equals(zones) && fake.apps.equals(apps),
                        "A failed snapshot changed the records");
                for (var logo : logos) for (var block : logo.gate().placed())
                    check(Placing.still(level.getBlockState(block.pos()), block.block()), "A failed snapshot changed the world");

                Files.delete(directory);
                Files.createDirectory(directory);
                for (int i = 0; i < 20; i++) {
                    var name = String.format(java.util.Locale.ROOT, "%019d-00000000-0000-0000-0000-000000000000.dat", i);
                    NbtIo.writeCompressed(new CompoundTag(), directory.resolve(name));
                }
                var moved = TownMoves.swap(server, fake.keeper, commandGame(fake), a.id(), b.id());
                check(moved.done(), "A writable snapshot did not allow the checked swap: " + moved.line());
                try (var files = Files.list(directory)) {
                    var names = files.map(file -> file.getFileName().toString()).sorted().toList();
                    check(names.size() == 20 && names.getFirst().startsWith("0000000000000000001-")
                            && !names.getLast().endsWith("-00000000-0000-0000-0000-000000000000.dat"),
                            "Snapshot retention did not keep the newest 20 files");
                }
            } finally {
                if (Files.isDirectory(directory)) try (var files = Files.list(directory)) {
                    for (var file : files.toList()) Files.delete(file);
                }
                Files.deleteIfExists(directory);
                if (existed) Files.move(saved, directory);
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_front", maxTicks = MAX_TICKS)
    public void entranceCommandFrontExchangesLogosAroundABlockedMat(GameTestHelper helper) {
        inTown(helper, 44000, new BlockPos(-60, 0, -60), new BlockPos(60, 0, 60), false, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "front-", "N0R0", "N0L0", "E1L0");
            var a = fake.apps.getFirst();
            var b = fake.apps.get(1);
            var c = fake.apps.getLast();
            var right = Town.plan(hub, a, Place.parse(a.place()).orElseThrow(), fake.ring);
            var left = Town.plan(hub, b, Place.parse(b.place()).orElseThrow(), fake.ring);
            var east = Town.plan(hub, c, Place.parse("E0L0").orElseThrow(), fake.ring);
            level.setBlockAndUpdate(right.at(2, 5, 1), block("red_concrete"));
            level.setBlockAndUpdate(left.at(2, 5, 1), block("blue_concrete"));
            level.setBlockAndUpdate(right.lights().getFirst(), Blocks.LIGHT.defaultBlockState().setValue(LightBlock.LEVEL, 9));
            for (var pos : east.doormat()) level.setBlockAndUpdate(pos, block("black_concrete"));
            try {
                var where = left.at(1, 5, 0);
                var stand = new ArmorStand(level, where.getX() + 0.5, where.getY(), where.getZ() + 0.5);
                check(level.addFreshEntity(stand), "Could not add the fixture's armor stand");
                var logos = hub.logos();
                var zones = ZoneData.get(server).zones();
                var apps = List.copyOf(fake.apps);
                try {
                    var refused = TownMoves.front(server, fake.keeper, commandGame(fake));
                    check(!refused.done() && refused.line().contains("armor_stand"), "Front did not refuse and name the entity: " + refused.line());
                    check(!stand.isRemoved() && hub.logos().equals(logos) && ZoneData.get(server).zones().equals(zones)
                            && fake.apps.equals(apps) && level.getBlockState(right.at(2, 5, 1)).is(block("red_concrete").getBlock()),
                            "A refused front began the exchange");
                } finally {
                    stand.discard();
                }
                var world = server.getWorldPath(LevelResource.ROOT);
                var directory = TownSeal.file(world).resolveSibling("entrance-snapshots");
                var olderSnapshots = snapshotFiles(directory);
                var sources = Map.of(a.id(), right, b.id(), left,
                        c.id(), Town.plan(hub, c, Place.parse(c.place()).orElseThrow(), fake.ring));
                var destinations = Map.of(a.id(), left, b.id(), right,
                        c.id(), Town.plan(hub, c, Place.parse("E0R0").orElseThrow(), fake.ring));
                var sourceCells = entranceStates(level, sources);
                var destinationCells = entranceStates(level, destinations);
                var result = TownMoves.front(server, fake.keeper, commandGame(fake));
                check(result.done(), "Front refused a safe exchange: " + result.line());
                check(place(server, a.id()).equals("N0L0") && place(server, b.id()).equals("N0R0")
                        && place(server, c.id()).equals("E0R0"), "Front chose the wrong places");
                check(level.getBlockState(left.at(2, 5, 1)).is(block("red_concrete").getBlock())
                        && level.getBlockState(right.at(2, 5, 1)).is(block("blue_concrete").getBlock()), "Front mixed up the two entrances");
                check(east.doormat().stream().allMatch(pos -> level.getBlockState(pos).is(block("black_concrete").getBlock())), "Front paved over a foreign mat");
                check(result.pass().lines().stream().anyMatch(line -> line.contains("E0L0") && line.contains("black_concrete")),
                        "Front did not name the blocked place and block: " + result.pass().lines());
                var reopened = reopen(server, world);
                check(!reopened.frozen() && reopened.logos().equals(hub.logos()), "Front did not flush the new town and seal");
                var created = new HashSet<>(snapshotFiles(directory));
                created.removeAll(olderSnapshots);
                check(created.size() == 1, "Front should create exactly one new recovery file");
                var backup = NbtIo.readCompressed(created.iterator().next(), net.minecraft.nbt.NbtAccounter.uncompressedQuota());
                var from = Map.of(a.id(), "N0R0", b.id(), "N0L0", c.id(), "E1L0");
                var to = Map.of(a.id(), "N0L0", b.id(), "N0R0", c.id(), "E0R0");
                checkSnapshot(backup.getListOrEmpty("entrances"), from, to, sourceCells);
                checkSnapshot(backup.getListOrEmpty("destinations"), to, Map.of(), destinationCells);
            } finally {
                for (var pos : east.doormat()) level.setBlockAndUpdate(pos, Blocks.GRASS_BLOCK.defaultBlockState());
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_clear", maxTicks = MAX_TICKS)
    public void entranceReviewClearOverDirt(GameTestHelper helper) {
        inTown(helper, 49400, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "dirt-clear-", "N0L0");
            var app = fake.apps.getFirst();
            var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
            var edit = plan.at(-1, 0, 0);
            var floor = edit.below();
            try {
                level.setBlockAndUpdate(floor, Blocks.DIRT.defaultBlockState());
                level.setBlockAndUpdate(edit, block("red_concrete"));
                var cleared = TownMoves.clear(server, fake.keeper, commandGame(fake), app.id());
                check(cleared.done(), "Clear refused the concrete over dirt: " + cleared.line());
                check(level.getBlockState(edit).isAir() && level.getBlockState(floor).is(Blocks.DIRT),
                        "Clear did not clear the concrete and leave the dirt");
            } finally {
                level.setBlockAndUpdate(edit, Blocks.AIR.defaultBlockState());
                level.setBlockAndUpdate(floor, Blocks.GRASS_BLOCK.defaultBlockState());
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_swap_dirt", maxTicks = MAX_TICKS)
    public void entranceReviewSwapOverDirt(GameTestHelper helper) {
        entranceReviewExchangeOverDirt(helper, 49800, false);
    }

    @GameTest(environment = "aresos-test:entrance_review_front_dirt", maxTicks = MAX_TICKS)
    public void entranceReviewFrontOverDirt(GameTestHelper helper) {
        entranceReviewExchangeOverDirt(helper, 50200, true);
    }

    private static void entranceReviewExchangeOverDirt(GameTestHelper helper, int offset, boolean front) {
        inTown(helper, offset, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "dirt-exchange-", "N0R0", "N0L0");
            var a = fake.apps.getFirst();
            var b = fake.apps.getLast();
            var from = Town.plan(hub, a, Place.parse(a.place()).orElseThrow(), fake.ring).at(-1, 0, 0);
            var to = Town.plan(hub, b, Place.parse(b.place()).orElseThrow(), fake.ring).at(-1, 0, 0);
            var concrete = block("red_concrete");
            try {
                level.setBlockAndUpdate(from.below(), Blocks.DIRT.defaultBlockState());
                level.setBlockAndUpdate(from, concrete);
                var result = front ? TownMoves.front(server, fake.keeper, commandGame(fake))
                        : TownMoves.swap(server, fake.keeper, commandGame(fake), a.id(), b.id());
                check(result.done(), "Exchange refused the concrete over dirt: " + result.line());
                check(place(server, a.id()).equals(b.place()) && place(server, b.id()).equals(a.place())
                        && level.getBlockState(to).equals(concrete) && level.getBlockState(from).isAir()
                        && level.getBlockState(from.below()).is(Blocks.DIRT), "Exchange misplaced the concrete or changed its ground");
            } finally {
                level.setBlockAndUpdate(from, Blocks.AIR.defaultBlockState());
                level.setBlockAndUpdate(to, Blocks.AIR.defaultBlockState());
                level.setBlockAndUpdate(from.below(), Blocks.GRASS_BLOCK.defaultBlockState());
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_return_dirt", maxTicks = MAX_TICKS)
    public void entranceReviewBuildsOnDirtAndFrontReusesIt(GameTestHelper helper) {
        inTown(helper, 50600, new BlockPos(-60, 0, -60), new BlockPos(60, 0, 60), false, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var rough = Place.parse("N0L0").orElseThrow();
            var hub = new HubData(HubLayout.LOOK, HubLayout.numbers(), GlobalPos.of(level.dimension(), home), FlatHub.build(level, home));
            HubData.store(server, hub);
            var app = app("dirt-return-app", "Dirt return", null, AppGroup.INTERNET, false, true);
            fake.apps.add(app);
            var plan = Town.plan(hub, app, rough, fake.ring);
            var dirt = List.of(plan.at(-1, 0, -1), plan.at(0, 0, -1), plan.doormat().getFirst());
            try {
                dirt.forEach(pos -> level.setBlockAndUpdate(pos, Blocks.DIRT.defaultBlockState()));
                var first = fake.pass(server);
                check(place(server, app.id()).equals(rough.name()) && first.lines().equals(List.of("The town is built: 1 logo. /apps lists it.")),
                        "The ordinary pass skipped the dirt: " + first.lines());
                check(hub.logo(app.id()).orElseThrow().gate().ground().contains(new AppZone.Placed(dirt.getLast(), "minecraft:dirt")),
                        "First build lost the original dirt under the mat");
                var away = TownMoves.move(server, fake.keeper, commandGame(fake), app.id(), AppGroup.GAMES);
                check(away.done() && dirt.stream().allMatch(pos -> level.getBlockState(pos).is(Blocks.DIRT)),
                        "Move away disturbed the original dirt: " + away.line());
                fake.change(app.id(), entry -> entry.withSpot(entry.place(), AppGroup.INTERNET.key()));
                var front = TownMoves.front(server, fake.keeper, commandGame(fake));
                check(front.done() && place(server, app.id()).equals(rough.name())
                        && front.pass().lines().stream().noneMatch(line -> line.contains("blocked")),
                        "Front skipped the vacant dirt: " + front.line() + " " + front.pass().lines());
                check(hub.logo(app.id()).orElseThrow().gate().ground().contains(new AppZone.Placed(dirt.getLast(), "minecraft:dirt")),
                        "Front lost the original dirt under the mat");
            } finally {
                finishCommandTown(level, hub);
                dirt.forEach(pos -> level.setBlockAndUpdate(pos, Blocks.GRASS_BLOCK.defaultBlockState()));
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_move_back", maxTicks = MAX_TICKS)
    public void entranceReviewMovesStraightBackToDirt(GameTestHelper helper) {
        inTown(helper, 52600, new BlockPos(-60, 0, -60), new BlockPos(60, 0, 60), false, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "dirt-move-", "N0L0");
            var app = fake.apps.getFirst();
            var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
            var floor = plan.at(0, 0, -1);
            try {
                level.setBlockAndUpdate(floor, Blocks.DIRT.defaultBlockState());
                var away = TownMoves.move(server, fake.keeper, commandGame(fake), app.id(), AppGroup.GAMES);
                check(away.done() && level.getBlockState(floor).is(Blocks.DIRT), "Move away disturbed the dirt: " + away.line());
                var back = TownMoves.move(server, fake.keeper, commandGame(fake), app.id(), AppGroup.INTERNET);
                check(back.done() && place(server, app.id()).equals(app.place()) && level.getBlockState(floor).is(Blocks.DIRT),
                        "Move did not return straight to the dirt: " + back.line());
            } finally {
                finishCommandTown(level, hub);
                level.setBlockAndUpdate(floor, Blocks.GRASS_BLOCK.defaultBlockState());
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_other_ground", maxTicks = MAX_TICKS)
    public void entranceReviewStillNamesHolesAndStone(GameTestHelper helper) {
        inTown(helper, 51000, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "other-ground-", "N0L0");
            var app = fake.apps.getFirst();
            var plan = Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring);
            var floor = plan.at(-1, 0, -1);
            try {
                for (var ground : List.of(Blocks.AIR, Blocks.STONE)) {
                    var state = ground.defaultBlockState();
                    level.setBlockAndUpdate(floor, state);
                    var before = hub.logos();
                    var result = TownMoves.clear(server, fake.keeper, commandGame(fake), app.id());
                    check(!result.done() && result.line().contains(Placing.id(state) + " at " + floor.toShortString()),
                            "Clear did not refuse and name the ground: " + result.line());
                    check(hub.logos().equals(before) && level.getBlockState(floor).equals(state), "Refused clear changed the site");
                }
            } finally {
                level.setBlockAndUpdate(floor, Blocks.GRASS_BLOCK.defaultBlockState());
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_trigger", maxTicks = MAX_TICKS)
    public void entranceReviewSwapProtectsAnotherTrigger(GameTestHelper helper) {
        entranceReviewProtectDoorway(helper, 51400, false);
    }

    @GameTest(environment = "aresos-test:entrance_review_return_floor", maxTicks = MAX_TICKS)
    public void entranceReviewSwapProtectsAnotherReturnFloor(GameTestHelper helper) {
        entranceReviewProtectDoorway(helper, 51800, true);
    }

    private static void entranceReviewProtectDoorway(GameTestHelper helper, int offset, boolean returnFloor) {
        inTown(helper, offset, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var pixels = new String[HubLayout.SIZE * HubLayout.SIZE];
            pixels[1] = "blue_concrete";
            var thin = GatePicture.ofBlocks(pixels, HubLayout.SIZE);
            var full = GatePicture.plain("orange_concrete", HubLayout.SIZE);
            fake.pictures.put("protected-door-0", returnFloor ? full : thin);
            fake.pictures.put("protected-door-1", returnFloor ? thin : full);
            var hub = commandTown(level, home, fake, "protected-door-", "N0L0", "N0R0");
            var a = fake.apps.getFirst();
            var b = fake.apps.getLast();
            var left = Town.plan(hub, a, Place.parse(a.place()).orElseThrow(), fake.pictures.get(a.id()));
            var right = Town.plan(hub, b, Place.parse(b.place()).orElseThrow(), fake.pictures.get(b.id()));
            var protectedCell = left.at(0, 0, returnFloor ? 11 : 6);
            var trigger = returnFloor ? home.offset(-6, 0, 0) : protectedCell;
            var exit = returnFloor ? protectedCell.above() : home.offset(-6, 0, 0);
            var his = new AppZone("protected-door-manual", "protected-door-handmade", level.dimension(), trigger, trigger,
                    new NetherHome.Home(level.dimension(), net.minecraft.world.phys.Vec3.atBottomCenterOf(exit), 0, 0), List.of());
            var zones = ZoneData.get(server);
            try {
                check(level.getBlockState(protectedCell).isAir() != returnFloor, "The fixture has the wrong protected cell");
                zones.add(his);
                var before = hub.logos();
                var beforeZones = zones.zones();
                var beforeCells = entranceStates(level, Map.of(a.id(), left, b.id(), right));
                var saves = List.copyOf(fake.saves);
                var directory = TownSeal.file(server.getWorldPath(LevelResource.ROOT)).resolveSibling("entrance-snapshots");
                var snapshots = snapshotFiles(directory);
                var result = TownMoves.swap(server, fake.keeper, commandGame(fake), a.id(), b.id());
                var reason = returnFloor ? "floor under the return point of " : "doorway of ";
                check(!result.done() && result.line().contains(reason + his.app()), "Swap did not name the protected doorway: " + result.line());
                check(hub.logos().equals(before) && zones.zones().equals(beforeZones) && fake.saves.equals(saves)
                        && snapshotFiles(directory).equals(snapshots)
                        && entranceStates(level, Map.of(a.id(), left, b.id(), right)).equals(beforeCells),
                        "A refused swap began making changes");
            } finally {
                zones.remove(zone -> zone.id().equals(his.id()));
                finishCommandTown(level, hub);
            }
        });
    }

    @GameTest(environment = "aresos-test:entrance_review_loading", maxTicks = MAX_TICKS)
    public void entranceReviewWaitsQuietlyUntilItCanRedraw(GameTestHelper helper) {
        inTown(helper, 52200, (level, home) -> {
            var server = level.getServer();
            var fake = new Fake();
            var hub = commandTown(level, home, fake, "load-review-", "N0L0", "N0R0", "N1L0");
            var original = List.copyOf(fake.apps);
            var plans = original.stream()
                    .map(app -> Town.plan(hub, app, Place.parse(app.place()).orElseThrow(), fake.ring)).toList();
            var blocked = original.getLast();
            fake.change(blocked.id(), app -> app.withNames(List.of("blocked")));
            var blocker = Town.plan(hub, fake.get(blocked.id()), Place.parse(blocked.place()).orElseThrow(), fake.ring).signSpace().getLast();
            var markers = plans.stream().map(plan -> plan.at(0, 0, 6)).toList();
            var delayed = new HashSet<>(markers);
            try {
                for (var app : original) older(hub, app.id());
                level.setBlockAndUpdate(blocker, Blocks.GLASS.defaultBlockState());
                fake.keeper = new TownKeeper();
                TownLoading.delayed = (world, pos) -> world == level && delayed.contains(pos);
                var waiting = fake.pass(server);
                check(waiting.pending() && waiting.lines().isEmpty(), "First visit spoke before loading: " + waiting.lines());
                var rebuilt = fake.keeper.rebuild(server, new TownKeeper.Programs(fake.apps, true), app -> Optional.of(fake.ring), spots -> { });
                check(rebuilt.lines().stream().anyMatch(line -> line.contains("3 more are") || line.contains("isn't loaded")),
                        "Rebuild did not report the unloaded entrances: " + rebuilt.lines());
                var swapped = TownMoves.swap(server, fake.keeper, commandGame(fake), original.getFirst().id(), original.get(1).id());
                check(!swapped.done() && swapped.line().contains("not loaded"), "Swap did not report the unloaded entrance: " + swapped.line());
                for (int i = 0; i < 2; i++) {
                    delayed.remove(markers.get(i));
                    var ready = fake.pass(server);
                    check(ready.lines().equals(List.of("The logo of " + original.get(i).name() + " was renewed.")),
                            "Loading did not renew just the ready logo: " + ready.lines());
                }
                delayed.clear();
                var refused = fake.pass(server);
                check(refused.pending() && refused.lines().size() == 1 && refused.lines().getFirst().contains("The sign needs space at ")
                        && refused.lines().getFirst().contains(blocker.toShortString()), "The lasting obstruction was not named: " + refused.lines());
                delayed.add(markers.getLast());
                check(fake.pass(server).lines().isEmpty(), "Unloading spoke after a lasting refusal");
                delayed.clear();
                check(fake.pass(server).lines().isEmpty(), "The same obstruction spoke twice");
            } finally {
                TownLoading.delayed = null;
                level.setBlockAndUpdate(blocker, Blocks.AIR.defaultBlockState());
                finishCommandTown(level, hub);
            }
        });
    }

    private static Set<Path> snapshotFiles(Path directory) throws IOException {
        if (!Files.isDirectory(directory)) return Set.of();
        try (var files = Files.list(directory)) { return Set.copyOf(files.toList()); }
    }

    private static Map<String, Map<BlockPos, CompoundTag>> entranceStates(ServerLevel level, Map<String, GatePlan> plans) {
        var result = new HashMap<String, Map<BlockPos, CompoundTag>>();
        plans.forEach((app, plan) -> {
            var cells = new HashMap<BlockPos, CompoundTag>();
            for (var pos : plan.entranceCells()) cells.put(pos, NbtUtils.writeBlockState(level.getBlockState(pos)));
            result.put(app, cells);
        });
        return result;
    }

    private static void checkSnapshot(ListTag entries, Map<String, String> places, Map<String, String> next,
                                      Map<String, Map<BlockPos, CompoundTag>> expected) {
        var remaining = new HashMap<>(expected);
        for (var entry : entries) {
            var tag = (CompoundTag) entry;
            var app = tag.getStringOr("app", "");
            var cells = remaining.remove(app);
            check(cells != null && places.get(app).equals(tag.getStringOr("place", ""))
                    && next.getOrDefault(app, "").equals(tag.getStringOr("next_place", "")), "Unexpected snapshot entry for " + app);
            for (var value : tag.getListOrEmpty("cells")) {
                var cell = (CompoundTag) value;
                var pos = BlockPos.CODEC.parse(NbtOps.INSTANCE, cell.get("pos")).getOrThrow();
                check(cell.getCompoundOrEmpty("state").equals(cells.remove(pos)), "Wrong or repeated snapshot state for " + app + " at " + pos);
            }
            check(cells.isEmpty(), "Snapshot missed cells for " + app);
        }
        check(remaining.isEmpty(), "Snapshot missed entrances " + remaining.keySet());
    }

    private interface Action { void run() throws IOException; }

    /** Runs an action that must refuse with a message containing {@code words}, and returns the refusal. */
    private static IOException refused(Action action, String words) {
        try { action.run(); }
        catch (IOException expected) {
            check(expected.getMessage().contains(words), "Refused for another reason: " + expected.getMessage());
            return expected;
        }
        throw new AssertionError("Not refused: expected \"" + words + "\"");
    }
}

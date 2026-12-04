package dev.aresos.hub;

import dev.aresos.config.AppDefinition;
import dev.aresos.AresOs;
import dev.aresos.names.NameRules;
import dev.aresos.save.WorldSaveState;
import dev.aresos.zone.AppZone;
import dev.aresos.zone.Entrance;
import dev.aresos.zone.EntranceChange;
import dev.aresos.zone.GateBuilder;
import dev.aresos.zone.GatePalette;
import dev.aresos.zone.GatePicture;
import dev.aresos.zone.GatePlan;
import dev.aresos.zone.ZoneData;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

import java.io.IOException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;

/**
 * The town's logos in the world (HUB.md 3.3 and 3.4): whether a place can take an app's logo now, building it there,
 * and taking it down. A town logo is a gate like one built by hand, built by {@link GateBuilder} with every block
 * going through {@code Placing}; it is recorded in {@code hub.dat} ({@link HubData.Logo}), its trigger zone in
 * {@code zones.dat} without a gate of its own. Who stands where ({@link Assignment}) and when the town is brought in
 * step are the caller's: every function here does one thing or refuses, changing nothing.
 */
public final class Town {
    /** The app a place is checked for when no app is asked about yet; it is never built. */
    private static final String PLACE_CHECK = "aresos-town-place-check";

    private Town() { }

    /**
     * Throws unless an app's logo could be built in a place now. {@link GateBuilder.NotLoaded} says the place is not
     * loaded (neither free nor blocked: try again later); any other refusal names what is in the way, and the place
     * is blocked. On top of a gate's own refusals, the town builds only where the floor under the logo, the layer in
     * front of it and the way in is untouched grass or a block of the hub (HUB.md 3.3).
     */
    public static void check(MinecraftServer server, AppDefinition app, Place place, GatePicture picture) throws IOException {
        var hub = hub(server);
        prepare(level(server, hub), hub, app.id(), plan(hub, app, place, picture), GateBuilder.Gone.NONE);
    }

    /**
     * Throws unless a place can take a logo now, whichever app's (HUB.md 3.3, "a place can be built on"), with the
     * same answers as {@link #check}. It plans a full front in the group's concrete: every picture's blocks are part
     * of it, so any app's logo builds where this passes, unless its longer name needs more air above the sign.
     */
    public static void check(MinecraftServer server, Place place) throws IOException {
        var hub = hub(server);
        var full = GatePicture.plain(GatePalette.name(place.group().concrete()), HubLayout.SIZE);
        prepare(level(server, hub), hub, PLACE_CHECK, place.plan(full, hub.home().dimension(), hub.home().pos(), "?", null), GateBuilder.Gone.NONE);
    }

    /**
     * Builds an app's logo in a place and records it, or throws with the reason and changes nothing. The sign shows
     * the app's name and its main short name. One logo an app: an app whose logo stands is refused. A frozen town
     * builds nothing.
     */
    public static HubData.Logo build(MinecraftServer server, AppDefinition app, Place place, GatePicture picture) throws IOException {
        var hub = hub(server);
        unfrozen(hub);
        if (hub.logo(app.id()).isPresent()) throw new IOException("The logo of " + app.name() + " already stands in the town.");
        var level = level(server, hub);
        var prepared = prepare(level, hub, app.id(), plan(hub, app, place, picture), GateBuilder.Gone.NONE);
        // Even a logo mined entirely to air still reserves its entrance.
        if (hub.logos().stream().anyMatch(logo -> logo.place().equals(place.name())))
            throw new IOException("An entrance already stands at " + place.name() + ".");
        var built = GateBuilder.place(prepared);
        var gate = built.gate().orElseThrow();
        // The town's zone opens the app and keeps its exit; its blocks are protected through hub.dat, not by the zone.
        var zone = new AppZone(built.id(), app.id(), built.dimension(), built.min(), built.max(), built.exit(), List.of());
        try {
            ZoneData.get(server).add(zone);
        } catch (IllegalArgumentException conflict) {
            GateBuilder.takeDown(level, gate, prepared.plan().sign());
            throw new IOException(conflict.getMessage());
        }
        var sign = prepared.plan().sign();
        var logo = new HubData.Logo(app.id(), place.name(), picture.hash(), GatePicture.CONVERTER, sign.name(),
                Optional.ofNullable(sign.shortName()).filter(name -> !name.isBlank()), zone.id(), gate, Optional.of(List.of()));
        hub.add(logo);
        return logo;
    }

    /**
     * Takes an app's logo down: each of its blocks that is still the recorded one (the doormat goes back to the ground
     * it replaced, grass that turned to dirt under it back to grass), its sign, its zone and its record. An edited entrance refuses removal. A sign or zone that is no longer what the town made (review fixes 1, step B,
     * point 2): a sign he edited, an entity or zone of his that took the recorded ID. Those stay and leave the record
     * with the logo, whose removal still counts as done. Refuses, changing nothing, while its place is not loaded
     * ({@link GateBuilder.NotLoaded}) or when something of his hangs on it, and in a frozen town.
     */
    public static GateBuilder.Removal remove(MinecraftServer server, String app) throws IOException {
        var hub = hub(server);
        var logo = hub.logo(app).orElseThrow(() -> new IOException("No logo of " + app + " stands in the town."));
        unfrozen(hub);
        var level = level(server, hub);
        requireUnedited(level, hub, logo);
        var removal = GateBuilder.takeDown(level, logo.gate(), hub.sign(logo).orElseThrow());
        ZoneData.get(server).remove(zone -> hub.made(logo, zone));
        hub.remove(app);
        return removal;
    }

    private static void requireUnedited(ServerLevel level, HubData hub, HubData.Logo logo) throws IOException {
        if (!inspect(level, hub, logo).edits().isEmpty())
            throw new IOException("You built on this entrance. Its edits must move with it.");
    }

    static Entrance.Inspection inspect(ServerLevel level, HubData hub, HubData.Logo logo) throws GateBuilder.NotLoaded {
        var place = Place.parse(logo.place()).orElseThrow();
        return Entrance.inspect(level, logo, hub.plan(place, logo.name(), logo.shortName().orElse(null)));
    }

    static void redraw(MinecraftServer server, AppDefinition app, Place place, GatePicture picture) throws IOException {
        var hub = hub(server);
        unfrozen(hub);
        var old = hub.logo(app.id()).orElseThrow();
        if (!place.name().equals(old.place())) throw new IOException("The entrance has moved.");
        hub.update(Entrance.redraw(level(server, hub), old, hub.sign(old).orElseThrow(), plan(hub, app, place, picture), picture));
    }

    /** Both the town records and the affected chunks must reach the same complete world save. */
    static boolean flush(MinecraftServer server) {
        var failures = WorldSaveState.of(server).failures;
        var before = failures.begin();
        try {
            boolean finished = server.saveEverything(false, true, true);
            failures.awaitWrites();
            return finished && failures.begin().revision() == before.revision();
        } catch (RuntimeException error) {
            AresOs.LOGGER.error("Could not flush the world after an entrance change", error);
            return false;
        }
    }

    /** The gate an app's logo is in a place of this town: its picture, its name and main short name on the sign. */
    public static GatePlan plan(HubData hub, AppDefinition app, Place place, GatePicture picture) {
        return place.plan(picture, hub.home().dimension(), hub.home().pos(), app.name(), NameRules.mainName(app));
    }

    private static GateBuilder.Prepared prepare(ServerLevel level, HubData hub, String app, GatePlan plan, GateBuilder.Gone gone) throws IOException {
        return prepare(level, hub, app, plan, gone, Set.of());
    }

    static GateBuilder.Prepared prepareEntrance(ServerLevel level, HubData hub, String app, GatePlan plan,
                                                GateBuilder.Gone gone, Set<BlockPos> formerGrass) throws IOException {
        var allowedDirt = new HashSet<>(formerGrass);
        allowedDirt.addAll(plan.doormat());
        var prepared = prepare(level, hub, app, plan, gone, allowedDirt);
        for (var pos : plan.doormat()) {
            var state = gone.blocks().getOrDefault(pos, level.getBlockState(pos));
            if (!EntranceChange.matGround(state)) throw new IOException("The mat would cover " + EntranceChange.blockAt(state, pos) + ".");
        }
        return prepared;
    }

    /** For front, a vacant place with a foreign block can be passed by. An unloaded place is checked later. */
    static String frontObstruction(ServerLevel level, HubData hub, AppDefinition app, Place at) {
        var plan = hub.plan(at, app.name(), NameRules.mainName(app));
        var cells = new java.util.ArrayList<>(plan.space());
        cells.addAll(plan.signSpace());
        cells.addAll(plan.doormat());
        if (!GateBuilder.loaded(level, cells)) return null;
        for (var pos : plan.doormat()) {
            var state = level.getBlockState(pos);
            if (!EntranceChange.matGround(state)) return EntranceChange.blockAt(state, pos);
        }
        for (var pos : cells) {
            if (plan.doormat().contains(pos)) continue;
            var state = level.getBlockState(pos);
            if (!state.isAir()) return EntranceChange.blockAt(state, pos);
            if (pos.getY() != plan.origin().getY()) continue;
            var floor = pos.below();
            var ground = level.getBlockState(floor);
            if (!ground.is(Blocks.GRASS_BLOCK) && !hub.holds(level, floor)
                    && !(plan.doormat().contains(floor) && EntranceChange.matGround(ground)))
                return EntranceChange.blockAt(ground, floor);
        }
        return null;
    }

    private static GateBuilder.Prepared prepare(ServerLevel level, HubData hub, String app, GatePlan plan,
                                                GateBuilder.Gone gone, Set<BlockPos> allowedDirt) throws IOException {
        var prepared = GateBuilder.prepare(level, app, plan, gone);
        for (var pos : plan.space()) {
            if (pos.getY() != plan.origin().getY()) continue;
            var floor = pos.below();
            var left = gone.blocks().get(floor);
            // A block of a logo that comes down first counts as what its take-down leaves.
            var ground = left != null ? left : level.getBlockState(floor);
            boolean grass = ground.is(Blocks.GRASS_BLOCK);
            boolean knownDirt = ground.is(Blocks.DIRT) && allowedDirt.contains(floor);
            if (!grass && !knownDirt && (left != null || !hub.holds(level, floor)))
                throw new IOException("The ground at " + floor.toShortString() + " isn't untouched grass. No blocks changed.");
        }
        return prepared;
    }

    /** The record of this world's town; refuses where there is none, or where other rules than these built it. */
    private static HubData hub(MinecraftServer server) throws IOException {
        var hub = HubData.get(server);
        if (hub == null) throw new IOException("This world is not a flat home: it has no town.");
        if (!HubLayout.LOOK.equals(hub.look())) throw new IOException("This town was built by other rules (" + hub.look() + ").");
        var refusal = hub.refusal();
        if (refusal.isPresent()) throw new IOException(TownKeeper.refused(server, refusal.get()));
        return hub;
    }

    /** Refuses in a frozen town (review fixes 2, point 1): it builds and removes nothing until he trusts its records. */
    private static void unfrozen(HubData hub) throws IOException {
        if (hub.frozen()) throw new IOException("The town is frozen: it builds and removes nothing until you type /aresos hub trust.");
    }

    private static ServerLevel level(MinecraftServer server, HubData hub) throws IOException {
        var level = server.getLevel(hub.home().dimension());
        if (level == null) throw new IOException("The town's dimension does not exist.");
        return level;
    }
}

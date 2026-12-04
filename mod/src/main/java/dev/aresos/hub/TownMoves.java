package dev.aresos.hub;

import dev.aresos.AresOs;
import dev.aresos.catalogue.AppGroup;
import dev.aresos.config.AppDefinition;
import dev.aresos.config.AppsConfig;
import dev.aresos.world.DesktopWorld;
import dev.aresos.zone.AppZone;
import dev.aresos.zone.EntranceChange;
import dev.aresos.zone.GateBuilder;
import dev.aresos.zone.GatePicture;
import dev.aresos.zone.ZoneData;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;

import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.function.Supplier;

/** Explicit town commands, checked and applied in one server tick. */
public final class TownMoves {
    private static final int TRIES = 3;

    private TownMoves() { }

    public record Said(boolean done, String line, TownKeeper.Pass pass) {
        static Said no(String line) { return new Said(false, line, TownKeeper.Pass.NOTHING); }
    }

    /** The token is the catalogue object used for all checks and for saving the new places. */
    public record Snapshot(Object token, TownKeeper.Programs programs) { }

    public interface Commit {
        /** False, with no places saved, when the catalogue has changed. */
        boolean save(Object token, Map<String, AppsConfig.Spot> spots) throws IOException;
    }

    public record Game(Supplier<Snapshot> catalogue, Function<AppDefinition, Optional<GatePicture>> pictures,
                       Consumer<AppDefinition> read, TownKeeper.Spots spots, Commit commit) {
        public TownKeeper.Programs programs() { return catalogue.get().programs(); }
    }

    // The helper publishes catalogue changes under this lock. Keep the token valid through the apps-file write.
    public static Said swap(MinecraftServer server, String first, String second) {
        synchronized (AresOs.class) {
            var keeper = TownKeeper.keeper(server);
            return swap(server, keeper, game(server, keeper), first, second);
        }
    }

    public static Said move(MinecraftServer server, String app, AppGroup group) {
        synchronized (AresOs.class) {
            var keeper = TownKeeper.keeper(server);
            return move(server, keeper, game(server, keeper), app, group);
        }
    }

    public static Said front(MinecraftServer server) {
        synchronized (AresOs.class) {
            var keeper = TownKeeper.keeper(server);
            return front(server, keeper, game(server, keeper));
        }
    }

    public static Said clear(MinecraftServer server, String app) {
        synchronized (AresOs.class) {
            var keeper = TownKeeper.keeper(server);
            return clear(server, keeper, game(server, keeper), app);
        }
    }

    private static Game game(MinecraftServer server, TownKeeper keeper) {
        return new Game(() -> {
            var apps = AresOs.apps();
            return new Snapshot(apps, new TownKeeper.Programs(apps, TownKeeper.complete()));
        }, keeper::picture, app -> keeper.read(server, List.of(app)), AresOs::saveSpots, AresOs::saveSpotsIf);
    }

    public static void told(MinecraftServer server, Said said) {
        if (said.done()) TownKeeper.keeper(server).tell(server, said.pass());
    }

    public static Said swap(MinecraftServer server, TownKeeper keeper, Game game, String first, String second) {
        String verb = "swapped";
        var snapshot = game.catalogue().get();
        var refusal = refusal(server, snapshot.programs().complete());
        if (refusal.isPresent()) return Said.no(refusal.get());
        var hub = HubData.get(server);
        var apps = wanted(snapshot);
        var a = apps.get(first);
        var b = apps.get(second);
        if (a == null || b == null) return Said.no("Nothing was " + verb + ": " + (a == null ? first : second) + " is not one of your installed apps.");
        if (first.equals(second)) return Said.no("Nothing was " + verb + ": name two different apps.");
        var from = hub.logo(first);
        var to = hub.logo(second);
        if (from.isEmpty()) return Said.no(why(server, a, verb));
        if (to.isEmpty()) return Said.no(why(server, b, verb));

        var left = place(from.get());
        var right = place(to.get());
        var targets = new LinkedHashMap<String, Destination>();
        targets.put(first, moved(a, right));
        targets.put(second, moved(b, left));
        return execute(server, keeper, game, snapshot, List.of(from.get(), to.get()), targets, Map.of(), verb,
                a.name() + " now stands at " + right.words() + ", and " + b.name() + " at " + left.words() + ".", List.of());
    }

    public static Said move(MinecraftServer server, TownKeeper keeper, Game game, String id, AppGroup group) {
        String verb = "moved";
        var snapshot = game.catalogue().get();
        var refusal = refusal(server, snapshot.programs().complete());
        if (refusal.isPresent()) return Said.no(refusal.get());
        var hub = HubData.get(server);
        var app = wanted(snapshot).get(id);
        if (app == null) return Said.no("Nothing was " + verb + ": " + id + " is not one of your installed apps.");
        var logo = hub.logo(id);
        if (logo.isEmpty()) return Said.no(why(server, app, verb));
        if (place(logo.get()).group() == group)
            return Said.no(app.name() + " already stands in " + group.title() + ", " + direction(group) + ". Nothing was " + verb + ".");

        var placeless = app.withSpot(null, handSet(app, group));
        var apps = snapshot.programs().apps().stream().map(entry -> entry.id().equals(id) ? placeless : entry).toList();
        var retained = new LinkedHashMap<String, Place>();
        for (var standing : hub.logos()) if (!standing.app().equals(id)) retained.put(standing.app(), place(standing));
        var passed = new HashSet<Place>();
        for (int tries = 1; ; tries++) {
            var to = keeper.plan(server, hub, apps, passed, retained).standing().get(id);
            if (to == null) return Said.no("Nothing was moved: every place of " + group.title() + " is blocked by something of yours.");
            try {
                var ready = prepare(server, game, hub, List.of(logo.get()), Map.of(id, moved(app, to)));
                return change(server, keeper, game, snapshot, ready, Map.of(), verb, app.name() + " now stands at " + to.words() + ".", List.of());
            } catch (Refused error) {
                if (!to.equals(error.tryAnother) || tries == TRIES) return Said.no("Nothing was " + verb + ": " + error.getMessage());
                passed.add(to);
            }
        }
    }

    public static Said front(MinecraftServer server, TownKeeper keeper, Game game) {
        String verb = "moved";
        var snapshot = game.catalogue().get();
        var refusal = refusal(server, snapshot.programs().complete());
        if (refusal.isPresent()) return Said.no(refusal.get());
        var hub = HubData.get(server);
        var apps = wanted(snapshot);
        var occupied = new LinkedHashMap<Place, HubData.Logo>();
        var retained = new LinkedHashMap<String, Place>();
        for (var logo : hub.logos()) {
            occupied.put(place(logo), logo);
            if (!apps.containsKey(logo.app())) retained.put(logo.app(), place(logo));
        }
        var order = apps.values().stream().sorted(Comparator.comparing(app -> !app.pinned()))
                .map(app -> new Assignment.App(app.id(), AppGroup.of(app), null, true)).toList();
        var skipped = new LinkedHashMap<Place, String>();
        var level = server.getLevel(hub.home().dimension());
        var assignment = Assignment.of(order, (app, candidate) -> {
            if (occupied.containsKey(candidate)) return false;
            var blocker = Town.frontObstruction(level, hub, apps.get(app.id()), candidate);
            if (blocker == null) return false;
            skipped.putIfAbsent(candidate, candidate.name() + " is blocked by " + blocker + ".");
            return true;
        }, retained);
        if (!assignment.unplaced().isEmpty())
            return Said.no("Nothing was moved: no free place for " + apps.get(assignment.unplaced().getFirst()).name() + ".");
        var targets = new LinkedHashMap<String, Destination>();
        var sources = new ArrayList<HubData.Logo>();
        var stationary = new LinkedHashMap<String, AppsConfig.Spot>();
        for (var app : snapshot.programs().apps()) {
            var at = retained.getOrDefault(app.id(), assignment.standing().get(app.id()));
            var standing = occupied.get(at);
            if (standing != null && standing.app().equals(app.id()) && !at.name().equals(app.place()))
                stationary.put(app.id(), new AppsConfig.Spot(at.name(), app.group()));
        }
        assignment.standing().forEach((id, to) -> {
            var old = hub.logo(id);
            if (old.filter(logo -> place(logo).equals(to)).isPresent()) return;
            old.ifPresent(sources::add);
            var app = apps.get(id);
            targets.put(id, new Destination(app.withSpot(to.name(), app.group()), to, true));
        });
        var lines = List.copyOf(skipped.values());
        if (targets.isEmpty()) {
            try {
                if (!stationary.isEmpty() && !game.commit().save(snapshot.token(), stationary))
                    return Said.no("Your apps changed just now. Nothing was moved; try again.");
            } catch (IOException | RuntimeException error) {
                return Said.no("Nothing was moved: " + error.getMessage());
            }
            return new Said(true, "Your logos already stand in their first available places.", new TownKeeper.Pass(lines, false, Set.of()));
        }
        return execute(server, keeper, game, snapshot, sources, targets, stationary, verb,
                "The town is arranged from the front. " + targets.size() + (targets.size() == 1 ? " logo placed." : " logos placed."), lines);
    }

    public static Said clear(MinecraftServer server, TownKeeper keeper, Game game, String query) {
        String verb = "cleared";
        var snapshot = game.catalogue().get();
        var refusal = refusal(server, snapshot.programs().complete());
        if (refusal.isPresent()) return Said.no(refusal.get());
        var hub = HubData.get(server);
        var apps = wanted(snapshot);
        var matches = hub.logo(query).map(List::of).orElseGet(() -> hub.logos().stream()
                .filter(logo -> logo.name().equalsIgnoreCase(query) || logo.shortName().stream().anyMatch(query::equalsIgnoreCase)
                        || apps.containsKey(logo.app()) && apps.get(logo.app()).names().stream().anyMatch(query::equalsIgnoreCase)).toList());
        if (matches.isEmpty()) return Said.no("No standing entrance matches " + query + ".");
        if (matches.size() != 1) return Said.no("Several entrances match " + query + ". Use an app ID: "
                + String.join(", ", matches.stream().map(HubData.Logo::app).toList()) + ".");
        var source = matches.getFirst();
        var app = apps.get(source.app());
        var targets = app == null ? Map.<String, Destination>of() : Map.of(app.id(), new Destination(moved(app, place(source)).app(), place(source), false));
        return execute(server, keeper, game, snapshot, matches, targets, Map.of(), verb,
                app == null ? source.name() + "'s entrance was cleared." : source.name() + " now has a fresh entrance.", List.of());
    }

    private record Destination(AppDefinition app, Place place, boolean carry) { }

    private static Destination moved(AppDefinition app, Place to) {
        var group = AppGroup.of(app) == to.group() ? app.group() : handSet(app, to.group());
        return new Destination(app.withSpot(to.name(), group), to, true);
    }

    private static final class Refused extends IOException {
        final Place tryAnother;

        Refused(String message) { this(message, null); }

        Refused(String message, Place tryAnother) {
            super(message);
            this.tryAnother = tryAnother;
        }
    }

    private record Ready(ServerLevel level, HubData hub, Map<String, EntranceChange.Source> sources,
                         Map<String, Destination> destinations, List<EntranceChange.Target> targets,
                         GateBuilder.Gone gone, EntranceChange.Writes writes) { }

    private static Ready prepare(MinecraftServer server, Game game, HubData hub,
                                 Collection<HubData.Logo> previous, Map<String, Destination> destinations) throws Refused {
        var pictures = new LinkedHashMap<String, GatePicture>();
        for (var dest : destinations.values()) {
            var app = dest.app();
            var picture = game.pictures().apply(app);
            if (picture.isEmpty()) {
                game.read().accept(app);
                throw new Refused("the town is still reading the picture of " + app.name() + ". Try again in a moment.");
            }
            pictures.put(app.id(), picture.get());
        }

        var level = server.getLevel(hub.home().dimension());
        var sources = new LinkedHashMap<String, EntranceChange.Source>();
        var zones = ZoneData.get(server);
        var leaving = new HashSet<String>();
        for (var logo : previous) {
            try {
                var plan = hub.plan(place(logo), logo.name(), logo.shortName().orElse(null));
                sources.put(logo.app(), EntranceChange.read(level, logo, plan));
            } catch (GateBuilder.NotLoaded notLoaded) {
                throw new Refused(logo.name() + "'s logo at " + place(logo).words() + " is not loaded. Stand at home and try again.");
            } catch (IOException unsafe) {
                throw new Refused(down(logo) + " " + unsafe.getMessage());
            }
            zones.zones().stream().filter(zone -> hub.made(logo, zone)).forEach(zone -> leaving.add(zone.id()));
        }
        var gone = EntranceChange.gone(sources.values(), leaving);
        for (var source : sources.values()) {
            try {
                EntranceChange.checkSource(level, source, gone);
            } catch (IOException unsafe) {
                throw new Refused(down(source.logo()) + " " + unsafe.getMessage());
            }
        }

        var targets = new ArrayList<EntranceChange.Target>();
        var arrivals = new ArrayList<AppZone>();
        var formerGrass = new HashSet<BlockPos>();
        previous.forEach(logo -> formerGrass.addAll(logo.gate().grass()));
        for (var dest : destinations.values()) {
            var app = dest.app();
            var at = dest.place();
            var picture = pictures.get(app.id());
            var plan = Town.plan(hub, app, at, picture);
            try {
                EntranceChange.checkOccupants(level, plan, gone);
            } catch (GateBuilder.NotLoaded notLoaded) {
                throw new Refused(at.words() + " is not loaded. Stand at home and try again.");
            } catch (IOException unsafe) {
                throw new Refused(cannotStand(dest, unsafe.getMessage()));
            }
            GateBuilder.Prepared build;
            try {
                build = Town.prepareEntrance(level, hub, app.id(), plan, gone, formerGrass);
            } catch (GateBuilder.NotLoaded notLoaded) {
                throw new Refused(at.words() + " is not loaded. Stand at home and try again.");
            } catch (IOException blocked) {
                throw new Refused(cannotStand(dest, blocked.getMessage()), at);
            }
            var target = EntranceChange.target(build, gone, dest.carry() ? sources.get(app.id()) : null, at.name(), picture, formerGrass);
            String conflict = zones.conflict(target.zone(), leaving, arrivals);
            if (conflict != null) throw new Refused(cannotStand(dest, conflict));
            arrivals.add(target.zone());
            targets.add(target);
        }

        var remaining = new ArrayList<>(hub.logos().stream().filter(logo -> !sources.containsKey(logo.app())).toList());
        targets.forEach(target -> remaining.add(target.logo()));
        try {
            hub.check(remaining);
            var writes = EntranceChange.checkWrites(level, gone, targets);
            return new Ready(level, hub, sources, destinations, targets, gone, writes);
        } catch (IOException | IllegalArgumentException unsafe) {
            throw new Refused(unsafe.getMessage());
        }
    }

    private static String down(HubData.Logo logo) {
        return logo.name() + "'s logo at " + place(logo).words() + " cannot come down.";
    }

    private static String cannotStand(Destination dest, String reason) {
        return dest.app().name() + "'s logo cannot stand at " + dest.place().words() + ". " + reason;
    }

    private static Said execute(MinecraftServer server, TownKeeper keeper, Game game, Snapshot snapshot,
                                Collection<HubData.Logo> sources, Map<String, Destination> destinations,
                                Map<String, AppsConfig.Spot> stationary, String verb, String done, List<String> lines) {
        try {
            var ready = prepare(server, game, HubData.get(server), sources, destinations);
            return change(server, keeper, game, snapshot, ready, stationary, verb, done, lines);
        } catch (Refused error) {
            return Said.no("Nothing was " + verb + ": " + error.getMessage());
        }
    }

    private static Said change(MinecraftServer server, TownKeeper keeper, Game game, Snapshot snapshot, Ready ready,
                               Map<String, AppsConfig.Spot> stationary, String verb, String done, List<String> lines) {
        var from = new LinkedHashMap<String, Place>();
        ready.sources().forEach((id, source) -> from.put(id, place(source.logo())));
        var to = new LinkedHashMap<String, Place>();
        var spots = new LinkedHashMap<>(stationary);
        ready.destinations().forEach((id, dest) -> {
            to.put(id, dest.place());
            spots.put(id, new AppsConfig.Spot(dest.place().name(), dest.app().group()));
        });
        Path backup;
        try {
            backup = EntranceSnapshots.write(ready.level(), ready.sources().values(), to, ready.hub());
        } catch (IOException | RuntimeException error) {
            AresOs.LOGGER.error("Could not save an entrance snapshot", error);
            return Said.no("Nothing was " + verb + ": the entrance snapshot could not be saved.");
        }

        try {
            ready.writes().apply();
            if (!game.commit().save(snapshot.token(), spots))
                return rollback(ready, backup, "Your apps changed just now. Nothing was " + verb + "; try again.");
        } catch (IOException | RuntimeException error) {
            return rollback(ready, backup, "Nothing was " + verb + ": " + error.getMessage());
        }

        var zones = ZoneData.get(server);
        zones.remove(zone -> ready.gone().zones().contains(zone.id()));
        ready.sources().keySet().forEach(ready.hub()::remove);
        for (var target : ready.targets()) {
            ready.hub().add(target.logo());
            var zone = target.zone();
            zones.add(new AppZone(zone.id(), zone.app(), zone.dimension(), zone.min(), zone.max(), zone.exit(), List.of()));
        }
        ready.gone().discarded().stream().map(ready.level()::getEntity).filter(Objects::nonNull).forEach(Entity::discard);
        var pass = keeper.arranged(server, ready.hub(), from, to, lines, !to.isEmpty());
        if (!Town.flush(server)) {
            done += " The world save did not finish. The entrance snapshot is " + backup.getFileName() + ".";
        } else {
            try {
                EntranceSnapshots.prune(backup);
            } catch (IOException | RuntimeException error) {
                AresOs.LOGGER.warn("Could not prune old entrance snapshots", error);
            }
        }
        return new Said(true, done, pass);
    }

    private static Said rollback(Ready ready, Path backup, String message) {
        try {
            if (ready.writes().rollback()) return Said.no(message);
        } catch (RuntimeException error) {
            AresOs.LOGGER.error("Could not roll back an entrance change", error);
        }
        return Said.no("The entrance change stopped and could not be fully rolled back. Its snapshot is " + backup.getFileName() + ".");
    }

    private static Optional<String> refusal(MinecraftServer server, boolean complete) {
        if (!DesktopWorld.isEnabled(server)) return Optional.of("Not an AresOS world.");
        if (TownKeeper.preparingHome(server)) return Optional.of("The town is still getting ready. Try again in a moment.");
        var hub = HubData.get(server);
        if (hub == null) return Optional.of("This world is not a flat home: it has no town.");
        if (!HubLayout.LOOK.equals(hub.look())) return Optional.of("This town was built by other rules (" + hub.look() + "). This AresOS cannot change it.");
        if (hub.refusal().isPresent()) return Optional.of(TownKeeper.refused(server, hub.refusal().get()));
        if (hub.frozen()) return Optional.of(TownKeeper.frozen(hub));
        if (server.getLevel(hub.home().dimension()) == null) return Optional.of("The town's dimension does not exist.");
        if (!complete) return Optional.of("The town waits for the system's list of programs. Nothing changed; try again in a moment.");
        return Optional.empty();
    }

    private static Map<String, AppDefinition> wanted(Snapshot snapshot) {
        var wanted = new LinkedHashMap<String, AppDefinition>();
        snapshot.programs().apps().stream().filter(TownKeeper::wanted).forEach(app -> wanted.putIfAbsent(app.id(), app));
        return wanted;
    }

    private static Place place(HubData.Logo logo) { return Place.parse(logo.place()).orElseThrow(); }

    private static String why(MinecraftServer server, AppDefinition app, String verb) {
        var where = Whereabouts.of(server, app, true);
        return "Nothing was " + verb + ": " + switch (where.kind()) {
            case WAITS -> app.name() + "'s logo is not built yet: " + where.place().words() + " is not loaded. Stand at home and try again.";
            case NO_PLACE -> app.name() + " has no logo: every place of " + AppGroup.of(app).title() + " is blocked by something of yours.";
            default -> app.name() + "'s logo is not built yet. Try again in a moment.";
        };
    }

    private static String handSet(AppDefinition app, AppGroup group) {
        return group == AppGroup.of(app.withSpot(app.place(), null)) ? null : group.key();
    }

    public static String direction(AppGroup group) { return group.outward().getSerializedName(); }
}

package dev.aresos.hub;

import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import dev.aresos.item.AppCommands;
import dev.aresos.world.DesktopWorld;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;

import static com.mojang.brigadier.arguments.StringArgumentType.getString;
import static com.mojang.brigadier.arguments.StringArgumentType.greedyString;

/** {@code /aresos hub rebuild}: the town built again from the rules (HUB.md 2.5). */
public final class HubCommands {
    private HubCommands() { }

    public static LiteralArgumentBuilder<CommandSourceStack> hub() {
        // Host-only where it is parsed, like /aresos app since package 35: no command block, function or other
        // player reaches it. The host is checked again when it runs.
        return Commands.literal("hub").requires(AppCommands::allowed)
                .then(Commands.literal("rebuild").executes(context -> rebuild(context.getSource())))
                .then(Commands.literal("trust").executes(context -> trust(context.getSource())))
                .then(Commands.literal("front").executes(context -> entrance(context.getSource(), null)))
                .then(Commands.literal("clear").then(Commands.argument("app", greedyString())
                        .suggests((context, builder) -> {
                            if (!AppCommands.allowed(context.getSource())) return builder.buildFuture();
                            var hub = HubData.get(context.getSource().getServer());
                            if (hub != null) for (var logo : hub.logos())
                                if (logo.app().startsWith(builder.getRemainingLowerCase())) builder.suggest(logo.app());
                            return builder.buildFuture();
                        })
                        .executes(context -> entrance(context.getSource(), getString(context, "app")))));
    }

    private static int entrance(CommandSourceStack source, String clear) throws CommandSyntaxException {
        var player = source.getPlayerOrException();
        var server = source.getServer();
        if (!DesktopWorld.isHost(server, player)) return refuse(source, "Only the singleplayer host can change the town.");
        var said = clear == null ? TownMoves.front(server) : TownMoves.clear(server, clear);
        if (!said.done()) return refuse(source, said.line());
        source.sendSuccess(() -> Component.literal(said.line()), false);
        TownMoves.told(server, said);
        return 1;
    }

    /** {@code /aresos hub trust}: the town's records are its own again and the freeze ends (review fixes 1 and 2). */
    private static int trust(CommandSourceStack source) throws CommandSyntaxException {
        var player = source.getPlayerOrException();
        var server = source.getServer();
        if (!DesktopWorld.isHost(server, player)) return refuse(source, "Only the singleplayer host can trust the town's records.");
        var hub = HubData.get(server);
        if (hub == null) return refuse(source, "This world is not a flat home: it has no town.");
        // Trust is for records that are this world's town's; a file that does not fit is never taken.
        if (hub.refusal().isPresent()) return refuse(source, TownKeeper.refused(server, hub.refusal().get()));
        var said = TownKeeper.trust(server);
        if (said.isEmpty()) return refuse(source, "Nothing of the town is frozen: its records are its own.");
        source.sendSuccess(() -> Component.literal(said.get()), false);
        return 1;
    }

    private static int rebuild(CommandSourceStack source) throws CommandSyntaxException {
        var player = source.getPlayerOrException();
        var server = source.getServer();
        if (!DesktopWorld.isHost(server, player)) return refuse(source, "Only the singleplayer host can rebuild the town.");
        var hub = HubData.get(server);
        if (hub == null) return refuse(source, "This world is not a flat home: it has no town to rebuild.");
        if (!HubLayout.LOOK.equals(hub.look()))
            return refuse(source, "This town was built by other rules (" + hub.look() + "). This AresOS cannot rebuild it.");
        if (hub.refusal().isPresent()) return refuse(source, TownKeeper.refused(server, hub.refusal().get()));
        // A frozen town takes nothing down and builds nothing (review fixes 2, point 1).
        if (hub.frozen()) return refuse(source, TownKeeper.frozen(hub));
        // Taking logos down needs the list that says which apps are installed, as every pass of the town does.
        if (!TownKeeper.complete())
            return refuse(source, "The town waits for the system's list of programs. Nothing was rebuilt; try again in a moment.");
        // Its line goes to his chat with the town's other lines.
        TownKeeper.rebuild(server);
        return 1;
    }

    private static int refuse(CommandSourceStack source, String why) {
        source.sendFailure(Component.literal(why));
        return 0;
    }
}

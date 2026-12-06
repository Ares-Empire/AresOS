package dev.aresos.client.mixin;

import dev.aresos.client.AppInput;
import dev.aresos.client.AresOsClient;
import dev.aresos.client.WalkInClient;
import net.minecraft.client.KeyboardHandler;
import net.minecraft.client.Minecraft;
import net.minecraft.client.input.KeyEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(KeyboardHandler.class)
public abstract class KeyboardAppInputMixin {
    @Inject(method = "keyPress", at = @At("HEAD"), cancellable = true)
    private void aresos$useInput(long handle, int action, KeyEvent event, CallbackInfo ci) {
        var client = Minecraft.getInstance();
        if (handle != client.getWindow().handle()) return;
        if (AresOsClient.repeatsSettingAction(client, action, event) || WalkInClient.key(client, action, event)) {
            ci.cancel();
            return;
        }
        AresOsClient.modeKeyInMenu(client, action, event);
        // Package 328b: with look = click a movement key starts look mode; Minecraft then walks as always.
        dev.aresos.client.ClickToLook.key(client, action, event);
        if (client.options.keyUse.matches(event)) {
            AppInput.onUseInput(client, action, false);
        }
    }
}

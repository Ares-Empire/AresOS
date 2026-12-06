package dev.aresos.shell;

/** The helper's four choices, in the order the AresOS menu cycles them. */
public enum OpenAppsColour {
    WHITE("white", "White", 0xffffff),
    GREEN("green", "Green", 0x55ff55),
    DIAMOND("diamond", "Diamond", 0x55ffff),
    GOLD("gold", "Gold", 0xffaa00);

    private static final OpenAppsColour[] COLOURS = values();
    public final String value;
    public final String label;
    public final int rgb;

    OpenAppsColour(String value, String label, int rgb) {
        this.value = value;
        this.label = label;
        this.rgb = rgb;
    }

    static OpenAppsColour reported(String value) {
        for (var colour : COLOURS) if (colour.value.equals(value)) return colour;
        return null;
    }

    OpenAppsColour next() {
        return COLOURS[(ordinal() + 1) % COLOURS.length];
    }
}

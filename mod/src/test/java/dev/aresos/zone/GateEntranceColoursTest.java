package dev.aresos.zone;

import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import java.awt.image.BufferedImage;
import java.util.Arrays;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class GateEntranceColoursTest {
    private static final int SIZE = 12;

    @BeforeAll static void bootstrap() {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
    }

    @Test void sixPixelsSurviveBehindTheOpeningAndAffectTheHash() {
        var cells = new String[SIZE * SIZE];
        Arrays.fill(cells, "white_concrete");
        String[] back = {"red_wool", "cyan_concrete", "yellow_concrete", "pink_concrete", "blue_concrete", "green_concrete"};
        for (int row = 0; row < 3; row++) System.arraycopy(back, 2 * row, cells, row * SIZE + 5, 2);
        var picture = GatePicture.ofBlocks(cells, SIZE);
        for (int row = 0; row < 3; row++) for (int column = 0; column < 2; column++) {
            assertNull(picture.at(5 + column, row));
            assertEquals(back[2 * row + column], picture.backBlock(column, row));
        }
        assertEquals("red_concrete", picture.matBlock(0));
        assertEquals("cyan_concrete", picture.matBlock(1));
        cells[2 * SIZE + 5] = "lime_concrete";
        assertNotEquals(picture.hash(), GatePicture.ofBlocks(cells, SIZE).hash());
    }

    @Test void glassClearCellsTakeTheNearestPictureCellWithTiesToTheLeft() {
        var cells = new String[SIZE * SIZE];
        cells[3] = "red_concrete";
        cells[7] = "blue_concrete";
        var picture = GatePicture.ofBlocks(cells, SIZE);
        assertEquals("red_concrete", picture.backBlock(0, 0), "Column 5 ties");
        assertEquals("blue_concrete", picture.backBlock(1, 0), "Column 6 is nearer the right");
        assertEquals("black_concrete", picture.at(4, 0), "The new door post was absent from the source");
    }

    @Test void anEmptyRowUsesTheFirstColouredRowAboveIt() {
        var cells = new String[SIZE * SIZE];
        cells[2 * SIZE + 1] = "yellow_concrete";
        cells[2 * SIZE + 10] = "cyan_concrete";
        cells[3 * SIZE + 5] = "pink_concrete";
        var picture = GatePicture.ofBlocks(cells, SIZE);
        for (int row = 0; row <= 2; row++) {
            assertEquals("yellow_concrete", picture.backBlock(0, row));
            assertEquals("cyan_concrete", picture.backBlock(1, row));
        }
    }

    @Test void anEmptyPictureHasBlackFallbackColours() {
        var picture = GatePicture.of(new BufferedImage(12, 12, BufferedImage.TYPE_INT_ARGB), SIZE);
        assertTrue(picture.isEmpty());
        for (int row = 0; row < 3; row++) for (int column = 0; column < 2; column++)
            assertEquals(GatePalette.BLACK, picture.backBlock(column, row));
        for (int column = 0; column < 2; column++) assertEquals(GatePalette.BLACK, picture.matBlock(column));
        // A lower coloured row cannot fill a higher one, even when the picture is otherwise nonempty.
        var cells = new String[SIZE * SIZE];
        cells[5] = "orange_concrete";
        picture = GatePicture.ofBlocks(cells, SIZE);
        assertEquals("orange_concrete", picture.backBlock(0, 0));
        assertEquals(GatePalette.BLACK, picture.backBlock(0, 1));
    }

    @Test void leftAndRightStayAsSeenFromInFrontForEveryFacing() {
        var cells = new String[SIZE * SIZE];
        cells[5] = "red_concrete";
        cells[6] = "cyan_concrete";
        var picture = GatePicture.ofBlocks(cells, SIZE);
        var right = Map.of(Direction.NORTH, Direction.EAST, Direction.EAST, Direction.SOUTH,
                Direction.SOUTH, Direction.WEST, Direction.WEST, Direction.NORTH);
        var origin = new BlockPos(10, 64, 15);
        for (var entry : right.entrySet()) {
            var plan = GatePlan.of(picture, Level.OVERWORLD, origin, entry.getKey(), "Fixture", null);
            var leftColumn = origin.relative(entry.getValue(), 5);
            var rightColumn = leftColumn.relative(entry.getValue());
            assertEquals("red_concrete", plan.blocks().get(leftColumn.relative(entry.getKey(), 2)), entry.getKey().toString());
            assertEquals("cyan_concrete", plan.blocks().get(rightColumn.relative(entry.getKey(), 2)), entry.getKey().toString());
            for (int depth = -2; depth < 2; depth++) {
                assertEquals("red_concrete", plan.doormatBlocks().get(leftColumn.below().relative(entry.getKey(), depth)));
                assertEquals("cyan_concrete", plan.doormatBlocks().get(rightColumn.below().relative(entry.getKey(), depth)));
            }
        }
    }
}

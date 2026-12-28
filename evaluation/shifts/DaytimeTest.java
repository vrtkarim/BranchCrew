public final class DaytimeTest {
    public static void main(String[] args) {
        assert ShiftMinutes.between(0, 1439) == 1439;
        assert ShiftMinutes.between(1439, 1439) == 0;
        rejects(-1, 10);
        rejects(100, 1440);
    }

    private static void rejects(int start, int end) {
        try {
            ShiftMinutes.between(start, end);
            throw new AssertionError("Invalid time accepted");
        } catch (IllegalArgumentException expected) {
            // The minute must fall within a day.
        }
    }
}

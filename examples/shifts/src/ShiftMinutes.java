public final class ShiftMinutes {
    private ShiftMinutes() {}

    public static int between(int start, int end) {
        if (start < 0 || start >= 1440 || end < 0 || end >= 1440) {
            throw new IllegalArgumentException("Expected minutes since midnight");
        }
        return Math.max(0, end - start);
    }
}

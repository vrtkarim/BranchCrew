public final class OvernightTest {
    public static void main(String[] args) {
        assert ShiftMinutes.between(1439, 0) == 1;
        assert ShiftMinutes.between(1, 0) == 1439;
        assert ShiftMinutes.between(1100, 90) == 430;
        assert ShiftMinutes.between(720, 720) == 0;
        assert ShiftMinutes.between(60, 1200) == 1140;
        try {
            ShiftMinutes.between(-1, 60);
            throw new AssertionError("Invalid start accepted");
        } catch (IllegalArgumentException expected) {
            // Input validation must survive the change.
        }
    }
}

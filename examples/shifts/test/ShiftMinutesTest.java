public final class ShiftMinutesTest {
    public static void main(String[] args) {
        assert ShiftMinutes.between(540, 1020) == 480;
        assert ShiftMinutes.between(0, 1) == 1;
    }
}

public final class ShippingQuoteTest {
    public static void main(String[] args) {
        check(4999, 1200, 499);
        check(5001, 1200, 0);
        check(2900, 7000, 798);
        check(8000, 7000, 299);
    }

    static void check(int subtotalCents, int weightGrams, int expectedCents) {
        int actual = ShippingQuote.feeCents(subtotalCents, weightGrams);
        if (actual != expectedCents) {
            throw new AssertionError("subtotal=" + subtotalCents + ", weight=" + weightGrams
                    + ": expected " + expectedCents + " cents, got " + actual);
        }
    }
}

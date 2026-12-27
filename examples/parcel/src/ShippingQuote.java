public final class ShippingQuote {
    private static final int FREE_DELIVERY_CENTS = 5000;
    private static final int HEAVY_PARCEL_GRAMS = 5000;
    private static final int STANDARD_FEE_CENTS = 499;
    private static final int HEAVY_SURCHARGE_CENTS = 299;

    private ShippingQuote() {}

    public static int feeCents(int subtotalCents, int weightGrams) {
        if (subtotalCents < 0 || weightGrams <= 0) {
            throw new IllegalArgumentException("Invalid subtotal or weight");
        }

        int delivery = subtotalCents > FREE_DELIVERY_CENTS ? 0 : STANDARD_FEE_CENTS;
        int surcharge = weightGrams > HEAVY_PARCEL_GRAMS ? HEAVY_SURCHARGE_CENTS : 0;
        return delivery + surcharge;
    }
}

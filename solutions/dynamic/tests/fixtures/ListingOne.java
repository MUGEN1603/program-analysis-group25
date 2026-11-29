// Listing 1 from the proposal, with an outer entry for the saved-operand check.
class ListingOne {
    static int helperRev0(int x) { return x > 0 ? 5 : 1; }
    static int helperRev1(int x) { return x > 0 ? 1 : 5; }
    static int helperRev2(int x) { return x > 0 ? 2 : 5; }

    static int callerRev0(int x) {
        if (x <= 0) return 0;
        return 10 / (helperRev0(x) - 1);
    }
    static int callerRev1(int x) {
        if (x <= 0) return 0;
        return 10 / (helperRev1(x) - 1);
    }
    static int callerRev2(int x) {
        if (x <= 0) return 0;
        return 10 / (helperRev2(x) - 1);
    }

    static int outerRev0(int x) { return callerRev0(x + 1); }
    static int outerRev1(int x) { return callerRev1(x + 1); }
    static int outerRev2(int x) { return callerRev2(x + 1); }

    public static void main(String[] args) throws Exception {
        for (String arg : args) {
            var fields = arg.split("=");
            try {
                System.out.println(ListingOne.class.getDeclaredMethod(fields[0], int.class)
                    .invoke(null, Integer.parseInt(fields[1])));
            } catch (java.lang.reflect.InvocationTargetException e) {
                if (!(e.getCause() instanceof ArithmeticException)) throw e;
                System.out.println("divide by zero");
            }
        }
    }
}

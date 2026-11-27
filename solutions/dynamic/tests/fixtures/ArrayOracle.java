import java.util.Arrays;
import jpamb.cases.Incremental;

class ArrayOracle {
    public static void main(String[] args) {
        for (int[] xs : new int[][]{null, {}, {0}, {1, 2, 2}, {-1, 5}}) {
            for (int n : new int[]{-1, 0, 2}) {
                for (String name : new String[]{"prefixSums", "rangeSum", "counts", "mostCommon", "lcmOf", "makeBuckets"}) {
                    try {
                        String value = switch (name) {
                            case "prefixSums" -> Arrays.toString(Incremental.prefixSumsRev0(xs));
                            case "rangeSum" -> String.valueOf(Incremental.rangeSumRev0(xs, 0, n));
                            case "counts" -> Arrays.toString(Incremental.countsRev0(xs,n));
                            case "mostCommon" -> String.valueOf(Incremental.mostCommonRev0(xs,n));
                            case "lcmOf" -> String.valueOf(Incremental.lcmOfRev0(xs));
                            case "makeBuckets" -> Arrays.toString(Incremental.makeBucketsRev0(n));
                            default -> throw new AssertionError();
                        };
                        System.out.println(value);
                    } catch (NullPointerException ex) { System.out.println("null pointer"); }
                    catch (ArrayIndexOutOfBoundsException ex) { System.out.println("out of bounds"); }
                    catch (ArithmeticException ex) { System.out.println("divide by zero"); }
                }
            }
        }
    }
}

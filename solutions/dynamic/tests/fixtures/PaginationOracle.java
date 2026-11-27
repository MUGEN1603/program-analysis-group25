import java.io.BufferedReader;
import java.io.InputStreamReader;
import jpamb.cases.Incremental;

// Compare concrete values with the checked-in classes. Run with assertions enabled.
class PaginationOracle {
    public static void main(String[] args) throws Exception {
        if (!Incremental.class.desiredAssertionStatus()) {
            throw new IllegalStateException("Use -ea");
        }
        BufferedReader input = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = input.readLine()) != null;) {
            String[] fields = line.split(" ");
            int x = Integer.parseInt(fields[1]);
            try {
                int result = switch (fields[0]) {
                    case "pageSize" -> Incremental.pageSizeRev0(x);
                    case "pageCount" -> Incremental.pageCountRev0(x, Integer.parseInt(fields[2]));
                    case "lastPageItems" -> Incremental.lastPageItemsRev0(x, Integer.parseInt(fields[2]));
                    case "itemsOnPage" -> Incremental.itemsOnPageRev0(
                        x, Integer.parseInt(fields[2]), Integer.parseInt(fields[3]));
                    default -> throw new IllegalArgumentException(line);
                };
                System.out.println(result);
            } catch (AssertionError expected) {
                System.out.println("assertion error");
            }
        }
    }
}

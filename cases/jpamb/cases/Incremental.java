package jpamb.cases;

import static jpamb.utils.Tag.TagType.*;

import jpamb.utils.Case;
import jpamb.utils.Tag;

public class Incremental {

  // we keep it in [1,50] to test its summary alone proving divisions safe until an edit allows 0
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev0(int requested) {
    if (requested <= 0) {
      return 10;
    }
    if (requested > 50) {
      return 50;
    }
    return requested;
  }

  // we divide by what pageSize returns to test re-analysing this only when pageSize may return 0
  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev0(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  // we check page against what pageCount returns to test an assert that depends on a callee
  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev0(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  // we feed one callee's result into another to test a bug that needs both callees' summaries
  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev0(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages - 1, items, requested);
  }

  // we return a new array one longer than xs to test summarising an array as non-null with a length
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> ok")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev0(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 0; i < xs.length; i++) {
      sums[i + 1] = sums[i] + xs[i];
    }
    return sums;
  }

  // we index the array prefixSums returns to test out of bounds that depends on its length summary
  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSumRev0(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev0(xs);
    return sums[to] - sums[from];
  }

  // we return null for n <= 0 to test summarising an array that may be null
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev0(int n) {
    if (n <= 0) {
      return null;
    }
    return new int[n];
  }

  // we write into what makeBuckets returns to test a null pointer that depends on its nullness
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev0(int[] values, int max) {
    int[] counts = makeBucketsRev0(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  // we read the length of what counts returns to test a null pointer caused by a callee's null
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev0(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // we return a boolean to test edits that change what it returns but not its [0,1] summary
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev0(int year) {
    return year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
  }

  // we return 28 to 31 to test callers keeping their results when an edit keeps this range
  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev0(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  // we check the day against daysInMonth to test a void method whose summary is only outcomes
  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev0(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev0(year, month);
  }

  // we call daysInMonth in a loop to test using a callee's summary inside a loop
  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev0(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  // we subtract two dayOfYear results to test an assert depending on two calls to one callee
  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetweenRev0(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) - dayOfYearRev0(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // we recurse on (b, a % b) to test summarising a method that depends on its own summary
  @Case("(12, 18) -> ok")
  @Case("(7, 0) -> ok")
  @Case("(0, 0) -> ok")
  @Tag({RECURSION})
  public static int gcdRev0(int a, int b) {
    if (b == 0) {
      return a;
    }
    return gcdRev0(b, a % b);
  }

  // we divide by what gcd returns to test a divide by zero that only (0, 0) triggers
  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcmRev0(int a, int b) {
    return a / gcdRev0(a, b) * b;
  }

  // we call lcm in a loop to test inheriting a callee's divide by zero through a loop
  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev0(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // we loop until n / base reaches 0 to test a summary that includes not terminating
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(5, 0) -> divide by zero")
  @Case("(5, 1) -> *")
  @Tag({LOOP})
  public static int digitCountRev0(int n, int base) {
    int count = 0;
    while (n != 0) {
      n = n / base;
      count++;
    }
    return count;
  }

  // we call digitCount to test a caller inheriting not terminating and divide by zero
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev0(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  // we pass base 16 to width to test a summary that warns about callee bugs this can't hit
  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidthRev0(int n) {
    return widthRev0(n, 16);
  }
}

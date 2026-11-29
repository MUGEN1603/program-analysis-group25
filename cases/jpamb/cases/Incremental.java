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

  // Revisions written by experiments/revisions.py

  // pageSizeRev1: <= 0 to < 1
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev1(int requested) {
    if (requested < 1) {
      return 10;
    }
    if (requested > 50) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev1(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev1(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev1(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev1(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev1(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev1(int items, int requested) {
    int pages = pageCount_pageSizeRev1(items, requested);
    return itemsOnPage_pageSizeRev1(pages - 1, items, requested);
  }

  // pageSizeRev2: > 50 to >= 51
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev2(int requested) {
    if (requested <= 0) {
      return 10;
    }
    if (requested >= 51) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev2(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev2(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev2(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev2(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev2(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev2(int items, int requested) {
    int pages = pageCount_pageSizeRev2(items, requested);
    return itemsOnPage_pageSizeRev2(pages - 1, items, requested);
  }

  // pageSizeRev3: <= to >
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev3(int requested) {
    if (requested > 0) {
      return 10;
    }
    if (requested > 50) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev3(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev3(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev3(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev3(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev3(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev3(int items, int requested) {
    int pages = pageCount_pageSizeRev3(items, requested);
    return itemsOnPage_pageSizeRev3(pages - 1, items, requested);
  }

  // pageSizeRev4: 0 to 1
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev4(int requested) {
    if (requested <= 1) {
      return 10;
    }
    if (requested > 50) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev4(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev4(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev4(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev4(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev4(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev4(int items, int requested) {
    int pages = pageCount_pageSizeRev4(items, requested);
    return itemsOnPage_pageSizeRev4(pages - 1, items, requested);
  }

  // pageSizeRev5: 10 to 11
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev5(int requested) {
    if (requested <= 0) {
      return 11;
    }
    if (requested > 50) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev5(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev5(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev5(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev5(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev5(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev5(int items, int requested) {
    int pages = pageCount_pageSizeRev5(items, requested);
    return itemsOnPage_pageSizeRev5(pages - 1, items, requested);
  }

  // pageSizeRev6: > to <=
  @Case("(0) -> ok")
  @Case("(20) -> ok")
  @Case("(500) -> ok")
  @Tag({CONDITIONAL})
  public static int pageSizeRev6(int requested) {
    if (requested <= 0) {
      return 10;
    }
    if (requested <= 50) {
      return 50;
    }
    return requested;
  }

  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCount_pageSizeRev6(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev6(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> assertion error")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageSizeRev6(int page, int items, int requested) {
    int pages = pageCount_pageSizeRev6(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev6(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageSizeRev6(int items, int requested) {
    int pages = pageCount_pageSizeRev6(items, requested);
    return itemsOnPage_pageSizeRev6(pages - 1, items, requested);
  }

  // pageCountRev1: >= 0 to > -1
  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev1(int items, int requested) {
    assert items > -1;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev1(int page, int items, int requested) {
    int pages = pageCountRev1(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev1(int items, int requested) {
    int pages = pageCountRev1(items, requested);
    return itemsOnPage_pageCountRev1(pages - 1, items, requested);
  }

  // pageCountRev2: >= to <
  @Case("(0, 10) -> assertion error")
  @Case("(95, 10) -> assertion error")
  @Case("(-1, 10) -> ok")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev2(int items, int requested) {
    assert items < 0;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> assertion error")
  @Case("(9, 95, 10) -> assertion error")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> ok")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev2(int page, int items, int requested) {
    int pages = pageCountRev2(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev2(int items, int requested) {
    int pages = pageCountRev2(items, requested);
    return itemsOnPage_pageCountRev2(pages - 1, items, requested);
  }

  // pageCountRev3: 0 to 1
  @Case("(0, 10) -> assertion error")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev3(int items, int requested) {
    assert items >= 1;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev3(int page, int items, int requested) {
    int pages = pageCountRev3(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev3(int items, int requested) {
    int pages = pageCountRev3(items, requested);
    return itemsOnPage_pageCountRev3(pages - 1, items, requested);
  }

  // pageCountRev4: / to *
  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev4(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev0(requested);
    int pages = items * size;
    if (items % size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> ok")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev4(int page, int items, int requested) {
    int pages = pageCountRev4(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev4(int items, int requested) {
    int pages = pageCountRev4(items, requested);
    return itemsOnPage_pageCountRev4(pages - 1, items, requested);
  }

  // pageCountRev5: % to /
  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev5(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items / size != 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev5(int page, int items, int requested) {
    int pages = pageCountRev5(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev5(int items, int requested) {
    int pages = pageCountRev5(items, requested);
    return itemsOnPage_pageCountRev5(pages - 1, items, requested);
  }

  // pageCountRev6: != to ==
  @Case("(0, 10) -> ok")
  @Case("(95, 10) -> ok")
  @Case("(-1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int pageCountRev6(int items, int requested) {
    assert items >= 0;
    int size = pageSizeRev0(requested);
    int pages = items / size;
    if (items % size == 0) {
      pages++;
    }
    return pages;
  }

  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> assertion error")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPage_pageCountRev6(int page, int items, int requested) {
    int pages = pageCountRev6(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Tag({CALL})
  public static int lastPageItems_pageCountRev6(int items, int requested) {
    int pages = pageCountRev6(items, requested);
    return itemsOnPage_pageCountRev6(pages - 1, items, requested);
  }

  // itemsOnPageRev1: >= 0 to > -1
  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev1(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page > -1 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev1(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev1(pages - 1, items, requested);
  }

  // itemsOnPageRev2: >= to <
  @Case("(0, 95, 10) -> assertion error")
  @Case("(9, 95, 10) -> assertion error")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev2(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page < 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> ok")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev2(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev2(pages - 1, items, requested);
  }

  // itemsOnPageRev3: 0 to 1
  @Case("(0, 95, 10) -> assertion error")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev3(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page >= 1 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev3(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev3(pages - 1, items, requested);
  }

  // itemsOnPageRev4: < to >=
  @Case("(0, 95, 10) -> assertion error")
  @Case("(9, 95, 10) -> assertion error")
  @Case("(10, 95, 10) -> ok")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev4(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page >= 0 && page >= pages;
    int size = pageSizeRev0(requested);
    if (page == pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev4(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev4(pages - 1, items, requested);
  }

  // itemsOnPageRev5: == to !=
  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev5(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page != pages - 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev5(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev5(pages - 1, items, requested);
  }

  // itemsOnPageRev6: - to +
  @Case("(0, 95, 10) -> ok")
  @Case("(9, 95, 10) -> ok")
  @Case("(10, 95, 10) -> assertion error")
  @Case("(0, -1, 10) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int itemsOnPageRev6(int page, int items, int requested) {
    int pages = pageCountRev0(items, requested);
    assert page >= 0 && page < pages;
    int size = pageSizeRev0(requested);
    if (page == pages + 1 && items % size != 0) {
      return items % size;
    }
    return size;
  }

  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItems_itemsOnPageRev6(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev6(pages - 1, items, requested);
  }

  // lastPageItemsRev1: - to +
  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev1(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages + 1, items, requested);
  }

  // lastPageItemsRev2: 1 to 2
  @Case("(95, 10) -> ok")
  @Case("(100, 10) -> ok")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev2(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages - 2, items, requested);
  }

  // lastPageItemsRev3: - to *
  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev3(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages * 1, items, requested);
  }

  // lastPageItemsRev4: 1 to 0
  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev4(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages - 0, items, requested);
  }

  // lastPageItemsRev5: 1 to -1
  @Case("(95, 10) -> assertion error")
  @Case("(100, 10) -> assertion error")
  @Case("(0, 10) -> assertion error")
  @Tag({CALL})
  public static int lastPageItemsRev5(int items, int requested) {
    int pages = pageCountRev0(items, requested);
    return itemsOnPageRev0(pages - -1, items, requested);
  }

  // prefixSumsRev1: 1 to 2
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> ok")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev1(int[] xs) {
    int[] sums = new int[xs.length + 2];
    for (int i = 0; i < xs.length; i++) {
      sums[i + 1] = sums[i] + xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> ok")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev1(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev1(xs);
    return sums[to] - sums[from];
  }

  // prefixSumsRev2: 0 to 1
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> ok")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev2(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 1; i < xs.length; i++) {
      sums[i + 1] = sums[i] + xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev2(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev2(xs);
    return sums[to] - sums[from];
  }

  // prefixSumsRev3: < to >=
  @Case("([I:]) -> out of bounds")
  @Case("([I:1, 2, 3]) -> ok")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev3(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 0; i >= xs.length; i++) {
      sums[i + 1] = sums[i] + xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev3(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev3(xs);
    return sums[to] - sums[from];
  }

  // prefixSumsRev4: + to -
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> out of bounds")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev4(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 0; i < xs.length; i++) {
      sums[i - 1] = sums[i] + xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> out of bounds")
  @Case("([I:1, 2, 3], 1, 2) -> out of bounds")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev4(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev4(xs);
    return sums[to] - sums[from];
  }

  // prefixSumsRev5: 1 to 2
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> out of bounds")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev5(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 0; i < xs.length; i++) {
      sums[i + 2] = sums[i] + xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> out of bounds")
  @Case("([I:1, 2, 3], 1, 2) -> out of bounds")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev5(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev5(xs);
    return sums[to] - sums[from];
  }

  // prefixSumsRev6: + to -
  @Case("([I:]) -> ok")
  @Case("([I:1, 2, 3]) -> ok")
  @Tag({ARRAY, LOOP})
  public static int[] prefixSumsRev6(int[] xs) {
    int[] sums = new int[xs.length + 1];
    for (int i = 0; i < xs.length; i++) {
      sums[i + 1] = sums[i] - xs[i];
    }
    return sums;
  }

  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSum_prefixSumsRev6(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev6(xs);
    return sums[to] - sums[from];
  }

  // rangeSumRev1: - to +
  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSumRev1(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev0(xs);
    return sums[to] + sums[from];
  }

  // rangeSumRev2: - to *
  @Case("([I:1, 2, 3], 0, 3) -> ok")
  @Case("([I:1, 2, 3], 1, 2) -> ok")
  @Case("([I:1, 2, 3], 0, 4) -> out of bounds")
  @Case("([I:1, 2, 3], -1, 2) -> out of bounds")
  @Tag({CALL, ARRAY})
  public static int rangeSumRev2(int[] xs, int from, int to) {
    int[] sums = prefixSumsRev0(xs);
    return sums[to] * sums[from];
  }

  // makeBucketsRev1: <= 0 to < 1
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev1(int n) {
    if (n < 1) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev1(int[] values, int max) {
    int[] counts = makeBucketsRev1(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev1(int[] values, int max) {
    int[] counts = counts_makeBucketsRev1(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // makeBucketsRev2: <= to >
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev2(int n) {
    if (n > 0) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> null pointer")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> null pointer")
  @Case("([I:0], -1) -> out of bounds")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev2(int[] values, int max) {
    int[] counts = makeBucketsRev2(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> null pointer")
  @Case("([I:], 3) -> null pointer")
  @Case("([I:5], 2) -> null pointer")
  @Case("([I:], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev2(int[] values, int max) {
    int[] counts = counts_makeBucketsRev2(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // makeBucketsRev3: 0 to 1
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev3(int n) {
    if (n <= 1) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev3(int[] values, int max) {
    int[] counts = makeBucketsRev3(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev3(int[] values, int max) {
    int[] counts = counts_makeBucketsRev3(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // makeBucketsRev4: <= to <
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev4(int n) {
    if (n < 0) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> out of bounds")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev4(int[] values, int max) {
    int[] counts = makeBucketsRev4(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev4(int[] values, int max) {
    int[] counts = counts_makeBucketsRev4(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // makeBucketsRev5: 0 to -1
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev5(int n) {
    if (n <= -1) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> out of bounds")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev5(int[] values, int max) {
    int[] counts = makeBucketsRev5(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev5(int[] values, int max) {
    int[] counts = counts_makeBucketsRev5(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // makeBucketsRev6: 0 to 2
  @Case("(3) -> ok")
  @Case("(0) -> ok")
  @Tag({ARRAY, CONDITIONAL})
  public static int[] makeBucketsRev6(int n) {
    if (n <= 2) {
      return null;
    }
    return new int[n];
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] counts_makeBucketsRev6(int[] values, int max) {
    int[] counts = makeBucketsRev6(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_makeBucketsRev6(int[] values, int max) {
    int[] counts = counts_makeBucketsRev6(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // countsRev1: + to -
  @Case("([I:1, 2, 2], 2) -> out of bounds")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev1(int[] values, int max) {
    int[] counts = makeBucketsRev0(max - 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> out of bounds")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_countsRev1(int[] values, int max) {
    int[] counts = countsRev1(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // countsRev2: 1 to 2
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> ok")
  @Case("([I:0], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev2(int[] values, int max) {
    int[] counts = makeBucketsRev0(max + 2);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_countsRev2(int[] values, int max) {
    int[] counts = countsRev2(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // countsRev3: 0 to 1
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> ok")
  @Case("([I:0], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev3(int[] values, int max) {
    int[] counts = makeBucketsRev0(max + 1);
    for (int i = 1; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> ok")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_countsRev3(int[] values, int max) {
    int[] counts = countsRev3(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // countsRev4: < to >=
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> out of bounds")
  @Case("([I:3], 2) -> ok")
  @Case("([I:0], -1) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev4(int[] values, int max) {
    int[] counts = makeBucketsRev0(max + 1);
    for (int i = 0; i >= values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] + 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> out of bounds")
  @Case("([I:5], 2) -> ok")
  @Case("([I:], -1) -> out of bounds")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_countsRev4(int[] values, int max) {
    int[] counts = countsRev4(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // countsRev5: + to -
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], -1) -> ok")
  @Case("([I:3], 2) -> out of bounds")
  @Case("([I:0], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int[] countsRev5(int[] values, int max) {
    int[] counts = makeBucketsRev0(max + 1);
    for (int i = 0; i < values.length; i++) {
      int v = values[i];
      counts[v] = counts[v] - 1;
    }
    return counts;
  }

  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommon_countsRev5(int[] values, int max) {
    int[] counts = countsRev5(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // mostCommonRev1: 0 to 1
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev1(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = 1;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // mostCommonRev2: 1 to 2
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev2(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = 0;
    for (int v = 2; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // mostCommonRev3: < to >=
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev3(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = 0;
    for (int v = 1; v >= counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // mostCommonRev4: > to <=
  @Case("([I:1, 2, 2], 2) -> ok")
  @Case("([I:], 3) -> ok")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev4(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = 0;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] <= counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // mostCommonRev5: 0 to -1
  @Case("([I:1, 2, 2], 2) -> out of bounds")
  @Case("([I:], 3) -> out of bounds")
  @Case("([I:5], 2) -> out of bounds")
  @Case("([I:], -1) -> null pointer")
  @Tag({CALL, ARRAY, LOOP})
  public static int mostCommonRev5(int[] values, int max) {
    int[] counts = countsRev0(values, max);
    int best = -1;
    for (int v = 1; v < counts.length; v++) {
      if (counts[v] > counts[best]) {
        best = v;
      }
    }
    return best;
  }

  // isLeapRev1: % 4 to % -4
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev1(int year) {
    return year % -4 == 0 && (year % 100 != 0 || year % 400 == 0);
  }

  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonth_isLeapRev1(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev1(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_isLeapRev1(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonth_isLeapRev1(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_isLeapRev1(int year, int month, int day) {
    checkDate_isLeapRev1(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonth_isLeapRev1(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_isLeapRev1(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_isLeapRev1(year, m2, d2) - dayOfYear_isLeapRev1(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // isLeapRev2: % 100 to % -100
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev2(int year) {
    return year % 4 == 0 && (year % -100 != 0 || year % 400 == 0);
  }

  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonth_isLeapRev2(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev2(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_isLeapRev2(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonth_isLeapRev2(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_isLeapRev2(int year, int month, int day) {
    checkDate_isLeapRev2(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonth_isLeapRev2(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_isLeapRev2(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_isLeapRev2(year, m2, d2) - dayOfYear_isLeapRev2(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // isLeapRev3: % 400 to % -400
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev3(int year) {
    return year % 4 == 0 && (year % 100 != 0 || year % -400 == 0);
  }

  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonth_isLeapRev3(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev3(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_isLeapRev3(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonth_isLeapRev3(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_isLeapRev3(int year, int month, int day) {
    checkDate_isLeapRev3(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonth_isLeapRev3(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_isLeapRev3(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_isLeapRev3(year, m2, d2) - dayOfYear_isLeapRev3(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // isLeapRev4: % to /
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev4(int year) {
    return year / 4 == 0 && (year % 100 != 0 || year % 400 == 0);
  }

  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonth_isLeapRev4(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev4(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_isLeapRev4(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonth_isLeapRev4(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_isLeapRev4(int year, int month, int day) {
    checkDate_isLeapRev4(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonth_isLeapRev4(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_isLeapRev4(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_isLeapRev4(year, m2, d2) - dayOfYear_isLeapRev4(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // isLeapRev5: 4 to 5
  @Case("(2024) -> ok")
  @Case("(1900) -> ok")
  @Case("(2000) -> ok")
  @Tag({CONDITIONAL})
  public static boolean isLeapRev5(int year) {
    return year % 5 == 0 && (year % 100 != 0 || year % 400 == 0);
  }

  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonth_isLeapRev5(int year, int month) {
    assert month >= 1 && month <= 12;
    if (month == 2) {
      return isLeapRev5(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_isLeapRev5(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonth_isLeapRev5(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_isLeapRev5(int year, int month, int day) {
    checkDate_isLeapRev5(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonth_isLeapRev5(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_isLeapRev5(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_isLeapRev5(year, m2, d2) - dayOfYear_isLeapRev5(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysInMonthRev1: >= 1 to > 0
  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev1(int year, int month) {
    assert month > 0 && month <= 12;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_daysInMonthRev1(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev1(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_daysInMonthRev1(int year, int month, int day) {
    checkDate_daysInMonthRev1(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev1(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_daysInMonthRev1(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_daysInMonthRev1(year, m2, d2) - dayOfYear_daysInMonthRev1(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysInMonthRev2: <= 12 to < 13
  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> ok")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev2(int year, int month) {
    assert month >= 1 && month < 13;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_daysInMonthRev2(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev2(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_daysInMonthRev2(int year, int month, int day) {
    checkDate_daysInMonthRev2(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev2(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_daysInMonthRev2(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_daysInMonthRev2(year, m2, d2) - dayOfYear_daysInMonthRev2(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysInMonthRev3: >= to <
  @Case("(2024, 2) -> assertion error")
  @Case("(2023, 4) -> assertion error")
  @Case("(2023, 1) -> assertion error")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev3(int year, int month) {
    assert month < 1 && month <= 12;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_daysInMonthRev3(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev3(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_daysInMonthRev3(int year, int month, int day) {
    checkDate_daysInMonthRev3(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev3(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_daysInMonthRev3(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_daysInMonthRev3(year, m2, d2) - dayOfYear_daysInMonthRev3(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysInMonthRev4: 1 to 2
  @Case("(2024, 2) -> ok")
  @Case("(2023, 4) -> ok")
  @Case("(2023, 1) -> assertion error")
  @Case("(2023, 13) -> assertion error")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev4(int year, int month) {
    assert month >= 2 && month <= 12;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDate_daysInMonthRev4(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev4(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_daysInMonthRev4(int year, int month, int day) {
    checkDate_daysInMonthRev4(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev4(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_daysInMonthRev4(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_daysInMonthRev4(year, m2, d2) - dayOfYear_daysInMonthRev4(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysInMonthRev5: <= to >
  @Case("(2024, 2) -> assertion error")
  @Case("(2023, 4) -> assertion error")
  @Case("(2023, 1) -> assertion error")
  @Case("(2023, 13) -> ok")
  @Tag({CALL, CONDITIONAL})
  public static int daysInMonthRev5(int year, int month) {
    assert month >= 1 && month > 12;
    if (month == 2) {
      return isLeapRev0(year) ? 29 : 28;
    }
    if (month == 4 || month == 6 || month == 9 || month == 11) {
      return 30;
    }
    return 31;
  }

  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> ok")
  @Tag({CALL})
  public static void checkDate_daysInMonthRev5(int year, int month, int day) {
    assert day >= 1 && day <= daysInMonthRev5(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_daysInMonthRev5(int year, int month, int day) {
    checkDate_daysInMonthRev5(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev5(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_daysInMonthRev5(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_daysInMonthRev5(year, m2, d2) - dayOfYear_daysInMonthRev5(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // checkDateRev1: >= 1 to > 0
  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev1(int year, int month, int day) {
    assert day > 0 && day <= daysInMonthRev0(year, month);
  }

  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_checkDateRev1(int year, int month, int day) {
    checkDateRev1(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_checkDateRev1(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_checkDateRev1(year, m2, d2) - dayOfYear_checkDateRev1(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // checkDateRev2: >= to <
  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> ok")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev2(int year, int month, int day) {
    assert day < 1 && day <= daysInMonthRev0(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_checkDateRev2(int year, int month, int day) {
    checkDateRev2(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_checkDateRev2(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_checkDateRev2(year, m2, d2) - dayOfYear_checkDateRev2(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // checkDateRev3: 1 to 2
  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev3(int year, int month, int day) {
    assert day >= 2 && day <= daysInMonthRev0(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_checkDateRev3(int year, int month, int day) {
    checkDateRev3(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_checkDateRev3(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_checkDateRev3(year, m2, d2) - dayOfYear_checkDateRev3(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // checkDateRev4: <= to >
  @Case("(2024, 2, 29) -> assertion error")
  @Case("(2023, 2, 29) -> ok")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev4(int year, int month, int day) {
    assert day >= 1 && day > daysInMonthRev0(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> ok")
  @Tag({CALL, LOOP})
  public static int dayOfYear_checkDateRev4(int year, int month, int day) {
    checkDateRev4(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_checkDateRev4(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_checkDateRev4(year, m2, d2) - dayOfYear_checkDateRev4(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // checkDateRev5: >= to >
  @Case("(2024, 2, 29) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Case("(2023, 1, 0) -> assertion error")
  @Case("(2023, 13, 1) -> assertion error")
  @Tag({CALL})
  public static void checkDateRev5(int year, int month, int day) {
    assert day > 1 && day <= daysInMonthRev0(year, month);
  }

  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYear_checkDateRev5(int year, int month, int day) {
    checkDateRev5(year, month, day);
    int total = day;
    for (int m = 1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_checkDateRev5(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYear_checkDateRev5(year, m2, d2) - dayOfYear_checkDateRev5(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // dayOfYearRev1: 1 to 2
  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev1(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = 2; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_dayOfYearRev1(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev1(year, m2, d2) - dayOfYearRev1(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // dayOfYearRev2: < to >=
  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev2(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = 1; m >= month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> ok")
  @Tag({CALL})
  public static int daysBetween_dayOfYearRev2(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev2(year, m2, d2) - dayOfYearRev2(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // dayOfYearRev3: 1 to 0
  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev3(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = 0; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_dayOfYearRev3(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev3(year, m2, d2) - dayOfYearRev3(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // dayOfYearRev4: < to <=
  @Case("(2023, 1, 1) -> ok")
  @Case("(2024, 3, 1) -> ok")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev4(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = 1; m <= month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_dayOfYearRev4(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev4(year, m2, d2) - dayOfYearRev4(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // dayOfYearRev5: 1 to -1
  @Case("(2023, 1, 1) -> assertion error")
  @Case("(2024, 3, 1) -> assertion error")
  @Case("(2023, 2, 29) -> assertion error")
  @Tag({CALL, LOOP})
  public static int dayOfYearRev5(int year, int month, int day) {
    checkDateRev0(year, month, day);
    int total = day;
    for (int m = -1; m < month; m++) {
      total += daysInMonthRev0(year, m);
    }
    return total;
  }

  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetween_dayOfYearRev5(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev5(year, m2, d2) - dayOfYearRev5(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysBetweenRev1: >= 0 to > -1
  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetweenRev1(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) - dayOfYearRev0(year, m1, d1);
    assert days > -1;
    return days;
  }

  // daysBetweenRev2: - to +
  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> ok")
  @Tag({CALL})
  public static int daysBetweenRev2(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) + dayOfYearRev0(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // daysBetweenRev3: >= to <
  @Case("(2024, 1, 1, 12, 31) -> assertion error")
  @Case("(2023, 3, 1, 2, 1) -> ok")
  @Tag({CALL})
  public static int daysBetweenRev3(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) - dayOfYearRev0(year, m1, d1);
    assert days < 0;
    return days;
  }

  // daysBetweenRev4: 0 to 1
  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> assertion error")
  @Tag({CALL})
  public static int daysBetweenRev4(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) - dayOfYearRev0(year, m1, d1);
    assert days >= 1;
    return days;
  }

  // daysBetweenRev5: - to *
  @Case("(2024, 1, 1, 12, 31) -> ok")
  @Case("(2023, 3, 1, 2, 1) -> ok")
  @Tag({CALL})
  public static int daysBetweenRev5(int year, int m1, int d1, int m2, int d2) {
    int days = dayOfYearRev0(year, m2, d2) * dayOfYearRev0(year, m1, d1);
    assert days >= 0;
    return days;
  }

  // gcdRev1: == to !=
  @Case("(12, 18) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({RECURSION})
  public static int gcdRev1(int a, int b) {
    if (b != 0) {
      return a;
    }
    return gcdRev1(b, a % b);
  }

  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcm_gcdRev1(int a, int b) {
    return a / gcdRev1(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_gcdRev1(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcm_gcdRev1(result, xs[i]);
    }
    return result;
  }

  // gcdRev2: 0 to 1
  @Case("(12, 18) -> divide by zero")
  @Case("(7, 0) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({RECURSION})
  public static int gcdRev2(int a, int b) {
    if (b == 1) {
      return a;
    }
    return gcdRev2(b, a % b);
  }

  @Case("(4, 6) -> divide by zero")
  @Case("(0, 5) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcm_gcdRev2(int a, int b) {
    return a / gcdRev2(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> divide by zero")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_gcdRev2(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcm_gcdRev2(result, xs[i]);
    }
    return result;
  }

  // gcdRev3: % to /
  @Case("(12, 18) -> ok")
  @Case("(7, 0) -> ok")
  @Case("(0, 0) -> ok")
  @Tag({RECURSION})
  public static int gcdRev3(int a, int b) {
    if (b == 0) {
      return a;
    }
    return gcdRev3(b, a / b);
  }

  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcm_gcdRev3(int a, int b) {
    return a / gcdRev3(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_gcdRev3(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcm_gcdRev3(result, xs[i]);
    }
    return result;
  }

  // gcdRev4: == to <=
  @Case("(12, 18) -> ok")
  @Case("(7, 0) -> ok")
  @Case("(0, 0) -> ok")
  @Tag({RECURSION})
  public static int gcdRev4(int a, int b) {
    if (b <= 0) {
      return a;
    }
    return gcdRev4(b, a % b);
  }

  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcm_gcdRev4(int a, int b) {
    return a / gcdRev4(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_gcdRev4(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcm_gcdRev4(result, xs[i]);
    }
    return result;
  }

  // gcdRev5: 0 to -1
  @Case("(12, 18) -> divide by zero")
  @Case("(7, 0) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({RECURSION})
  public static int gcdRev5(int a, int b) {
    if (b == -1) {
      return a;
    }
    return gcdRev5(b, a % b);
  }

  @Case("(4, 6) -> divide by zero")
  @Case("(0, 5) -> divide by zero")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcm_gcdRev5(int a, int b) {
    return a / gcdRev5(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> divide by zero")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_gcdRev5(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcm_gcdRev5(result, xs[i]);
    }
    return result;
  }

  // lcmRev1: / to *
  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> ok")
  @Tag({CALL})
  public static int lcmRev1(int a, int b) {
    return a * gcdRev0(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_lcmRev1(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev1(result, xs[i]);
    }
    return result;
  }

  // lcmRev2: * to /
  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcmRev2(int a, int b) {
    return a / gcdRev0(a, b) / b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_lcmRev2(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev2(result, xs[i]);
    }
    return result;
  }

  // lcmRev3: / to %
  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcmRev3(int a, int b) {
    return a % gcdRev0(a, b) * b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_lcmRev3(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev3(result, xs[i]);
    }
    return result;
  }

  // lcmRev4: * to +
  @Case("(4, 6) -> ok")
  @Case("(0, 5) -> ok")
  @Case("(0, 0) -> divide by zero")
  @Tag({CALL})
  public static int lcmRev4(int a, int b) {
    return a / gcdRev0(a, b) + b;
  }

  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOf_lcmRev4(int[] xs) {
    int result = 1;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev4(result, xs[i]);
    }
    return result;
  }

  // lcmOfRev1: 1 to 2
  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev1(int[] xs) {
    int result = 2;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // lcmOfRev2: 0 to 1
  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev2(int[] xs) {
    int result = 1;
    for (int i = 1; i < xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // lcmOfRev3: < to >=
  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> out of bounds")
  @Case("([I:0, 0]) -> ok")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev3(int[] xs) {
    int result = 1;
    for (int i = 0; i >= xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // lcmOfRev4: 1 to 0
  @Case("([I:2, 3, 4]) -> ok")
  @Case("([I:]) -> ok")
  @Case("([I:0, 0]) -> divide by zero")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev4(int[] xs) {
    int result = 0;
    for (int i = 0; i < xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // lcmOfRev5: 0 to -1
  @Case("([I:2, 3, 4]) -> out of bounds")
  @Case("([I:]) -> out of bounds")
  @Case("([I:0, 0]) -> out of bounds")
  @Tag({CALL, ARRAY, LOOP})
  public static int lcmOfRev5(int[] xs) {
    int result = 1;
    for (int i = -1; i < xs.length; i++) {
      result = lcmRev0(result, xs[i]);
    }
    return result;
  }

  // digitCountRev1: 0 to 1
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(5, 0) -> divide by zero")
  @Case("(5, 1) -> *")
  @Tag({LOOP})
  public static int digitCountRev1(int n, int base) {
    int count = 1;
    while (n != 0) {
      n = n / base;
      count++;
    }
    return count;
  }

  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int width_digitCountRev1(int n, int base) {
    int digits = digitCountRev1(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_digitCountRev1(int n) {
    return width_digitCountRev1(n, 16);
  }

  // digitCountRev2: != to ==
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> *")
  @Case("(5, 0) -> ok")
  @Case("(5, 1) -> ok")
  @Tag({LOOP})
  public static int digitCountRev2(int n, int base) {
    int count = 0;
    while (n == 0) {
      n = n / base;
      count++;
    }
    return count;
  }

  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> *")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> ok")
  @Case("(7, 1) -> ok")
  @Tag({CALL, CONDITIONAL})
  public static int width_digitCountRev2(int n, int base) {
    int digits = digitCountRev2(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> *")
  @Tag({CALL})
  public static int hexWidth_digitCountRev2(int n) {
    return width_digitCountRev2(n, 16);
  }

  // digitCountRev3: 0 to 1
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> *")
  @Case("(5, 0) -> divide by zero")
  @Case("(5, 1) -> *")
  @Tag({LOOP})
  public static int digitCountRev3(int n, int base) {
    int count = 0;
    while (n != 1) {
      n = n / base;
      count++;
    }
    return count;
  }

  @Case("(99, 10) -> *")
  @Case("(0, 10) -> *")
  @Case("(-42, 10) -> *")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int width_digitCountRev3(int n, int base) {
    int digits = digitCountRev3(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> *")
  @Case("(-1) -> *")
  @Case("(0) -> *")
  @Tag({CALL})
  public static int hexWidth_digitCountRev3(int n) {
    return width_digitCountRev3(n, 16);
  }

  // digitCountRev4: / to *
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(5, 0) -> ok")
  @Case("(5, 1) -> *")
  @Tag({LOOP})
  public static int digitCountRev4(int n, int base) {
    int count = 0;
    while (n != 0) {
      n = n * base;
      count++;
    }
    return count;
  }

  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> ok")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int width_digitCountRev4(int n, int base) {
    int digits = digitCountRev4(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_digitCountRev4(int n) {
    return width_digitCountRev4(n, 16);
  }

  // digitCountRev5: 0 to -1
  @Case("(1234, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(5, 0) -> divide by zero")
  @Case("(5, 1) -> *")
  @Tag({LOOP})
  public static int digitCountRev5(int n, int base) {
    int count = -1;
    while (n != 0) {
      n = n / base;
      count++;
    }
    return count;
  }

  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int width_digitCountRev5(int n, int base) {
    int digits = digitCountRev5(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_digitCountRev5(int n) {
    return width_digitCountRev5(n, 16);
  }

  // widthRev1: < 0 to <= -1
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev1(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n <= -1) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_widthRev1(int n) {
    return widthRev1(n, 16);
  }

  // widthRev2: == to !=
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev2(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits != 0) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_widthRev2(int n) {
    return widthRev2(n, 16);
  }

  // widthRev3: 0 to 1
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev3(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits == 1) {
      return 1;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_widthRev3(int n) {
    return widthRev3(n, 16);
  }

  // widthRev4: 1 to 2
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev4(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits == 0) {
      return 2;
    }
    if (n < 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_widthRev4(int n) {
    return widthRev4(n, 16);
  }

  // widthRev5: < to >=
  @Case("(99, 10) -> ok")
  @Case("(0, 10) -> ok")
  @Case("(-42, 10) -> ok")
  @Case("(7, 0) -> divide by zero")
  @Case("(7, 1) -> *")
  @Tag({CALL, CONDITIONAL})
  public static int widthRev5(int n, int base) {
    int digits = digitCountRev0(n, base);
    if (digits == 0) {
      return 1;
    }
    if (n >= 0) {
      return digits + 1;
    }
    return digits;
  }

  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidth_widthRev5(int n) {
    return widthRev5(n, 16);
  }

  // hexWidthRev1: 16 to 17
  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidthRev1(int n) {
    return widthRev0(n, 17);
  }

  // hexWidthRev2: 16 to 15
  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidthRev2(int n) {
    return widthRev0(n, 15);
  }

  // hexWidthRev3: 16 to 0
  @Case("(255) -> divide by zero")
  @Case("(-1) -> divide by zero")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidthRev3(int n) {
    return widthRev0(n, 0);
  }

  // hexWidthRev4: 16 to -16
  @Case("(255) -> ok")
  @Case("(-1) -> ok")
  @Case("(0) -> ok")
  @Tag({CALL})
  public static int hexWidthRev4(int n) {
    return widthRev0(n, -16);
  }
}

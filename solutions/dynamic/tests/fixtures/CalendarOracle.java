import jpamb.cases.Calls;
import jpamb.cases.Incremental;

class CalendarOracle {
    public static void main(String[] args) {
        for (boolean flag : new boolean[]{false, true}) {
            try {
                Calls.callsAssertIf(flag);
                System.out.println("void");
            } catch (AssertionError ex) {
                System.out.println("assertion error");
            }
        }
        for (int year : new int[]{1900, 2000, 2023, 2024}) {
            System.out.println(Incremental.isLeapRev0(year));
            for (int day : new int[]{28, 29, 30}) {
                try {
                    Incremental.checkDateRev0(year, 2, day);
                    System.out.println("void");
                } catch (AssertionError ex) {
                    System.out.println("assertion error");
                }
            }
        }
    }
}

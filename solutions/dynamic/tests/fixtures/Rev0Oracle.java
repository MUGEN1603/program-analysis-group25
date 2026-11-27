import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.InvocationTargetException;
import java.util.Arrays;
import jpamb.cases.Incremental;

// Read terminating annotation inputs and invoke the checked-in Rev0 classes with -ea.
class Rev0Oracle {
    public static void main(String[] args) throws Exception {
        var reader = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = reader.readLine()) != null;) {
            String[] parts = line.split(" ");
            Class<?>[] types = new Class<?>[parts.length - 1];
            Object[] values = new Object[types.length];
            for (int i = 0; i < types.length; i++) {
                String arg = parts[i + 1];
                if (arg.startsWith("[")) {
                    types[i] = int[].class;
                    values[i] = arg.equals("[]") ? new int[0] : Arrays.stream(
                        arg.substring(1, arg.length() - 1).split(",")).mapToInt(Integer::parseInt).toArray();
                } else {
                    types[i] = int.class;
                    values[i] = Integer.parseInt(arg);
                }
            }
            var method = Incremental.class.getDeclaredMethod(parts[0], types);
            try {
                Object result = method.invoke(null, values);
                if (result instanceof int[] array) System.out.println(Arrays.toString(array));
                else if (method.getReturnType() == void.class) System.out.println("void");
                else System.out.println(result);
            } catch (InvocationTargetException e) {
                switch (e.getCause()) {
                    case AssertionError ex -> System.out.println("assertion error");
                    case NullPointerException ex -> System.out.println("null pointer");
                    case ArithmeticException ex -> System.out.println("divide by zero");
                    case ArrayIndexOutOfBoundsException ex -> System.out.println("out of bounds");
                    default -> throw e;
                }
            }
        }
    }
}

"""Value snapshots of one-dimensional Java int arrays. Reference 0 denotes null."""

from dataclasses import dataclass

from recorded_calls import int_arguments

import jvm
import jvm.state as vm

INT_ARRAY = jvm.Array(jvm.Int())
MAX_ARRAY_CELLS = 4096
ARRAY_OPS = {
    "arraylength",
    "newarray",
    "array_load",
    "array_store",
    "array-load",
    "array-store",
}


@dataclass(frozen=True)
class IntArray:
    ref: int
    values: tuple[int, ...]

    def __post_init__(self):
        if type(self.ref) is not int or self.ref < 0 or (not self.ref and self.values):
            raise ValueError("Invalid int array reference")
        object.__setattr__(self, "values", int_arguments(self.values))


def supports_signature(method):
    types = (jvm.Int(), jvm.Boolean(), INT_ARRAY)
    return all(
        p in types for p in method.extension.params
    ) and method.extension.return_type in (*types, None)


def array_image(heap, ref):
    if not isinstance(ref, vm.StackReference):
        raise NotImplementedError("Expected an int array reference")
    if not ref.value:
        return IntArray(0, ())
    cell = heap[ref]
    if not isinstance(cell, vm.HeapArray) or cell.contains != jvm.Int():
        raise NotImplementedError("Only one-dimensional int arrays can be observed")
    return IntArray(ref.value, tuple(cell.values))


def observe(heap, operand, declared):
    if declared == INT_ARRAY:
        return array_image(heap, operand)
    if not isinstance(operand, vm.StackInt):
        raise NotImplementedError("Unsupported observation")
    # invokestatic passes the integer stack operand unchanged. A boolean return
    # has already been narrowed by ireturn, while a boolean argument need not be.
    if declared == jvm.Boolean() and operand.value in (0, 1):
        return bool(operand.value)
    return operand.value


def arguments_after(heap, before):
    return tuple(
        array_image(heap, vm.StackReference(a.ref)) if isinstance(a, IntArray) else a
        for a in before
    )


@dataclass(frozen=True)
class HeapPosition:
    objects: int
    cells: int

    def __post_init__(self):
        if type(self.objects) is not int or self.objects < 0:
            raise ValueError("Invalid heap object count")
        if type(self.cells) is not int or not 0 <= self.cells <= MAX_ARRAY_CELLS:
            raise ValueError("Invalid array cell count")


EMPTY_HEAP = HeapPosition(0, 0)


def initialize_arguments(frame, heap, args, params, before=None):
    # A replay can reach only its argument arrays and subsequent allocations.
    # Reserve the other caller slots so new references retain their JVM IDs.
    if before is not None:
        heap.memory.extend([vm.HeapArray(jvm.Int(), [])] * before.objects)
    arrays = {}
    allocated = 0
    for i, (arg, param) in enumerate(zip(args, params, strict=True)):
        if param == INT_ARRAY:
            if not isinstance(arg, IntArray):
                raise ValueError("Expected int array input with an explicit reference")
            if arg.ref and arg.ref not in arrays:
                if before is None and arg.ref != len(arrays) + 1:
                    raise ValueError("Number array inputs in first-occurrence order")
                allocated += len(arg.values)
                if allocated > MAX_ARRAY_CELLS:
                    raise NotImplementedError("Input exceeds array allocation limit")
                contents = vm.HeapArray(jvm.Int(), list(arg.values))
                if before is None:
                    heap.new(contents)
                elif arg.ref > before.objects or allocated > before.cells:
                    raise ValueError("Array exceeds recorded caller heap")
                else:
                    heap.memory[arg.ref - 1] = contents
                arrays[arg.ref] = arg
            elif arg.ref and arrays[arg.ref] != arg:
                raise ValueError(
                    "Aliased inputs must describe the same initial contents"
                )
            frame.locals[i] = vm.StackReference(arg.ref)
        elif param == jvm.Boolean():
            if type(arg) is not bool:
                if before is None:
                    raise ValueError("Expected a boolean argument")
                int_arguments((arg,))
            frame.locals[i] = vm.StackInt(int(arg))
        elif param == jvm.Int():
            int_arguments((arg,))
            frame.locals[i] = vm.StackInt(arg)
        else:
            raise NotImplementedError(f"Unsupported parameter {param}")
    return before.cells if before is not None else allocated

// ghidra_find_font_lookup.java
// Find functions whose body reads a "this"-relative offset commonly used by the
// font glyph lookup (hash map at +0x38/+0x3c/+0x44/+0x48). Lists every
// instruction with a displacement operand of +0x48 or +0x44 (mod/mem) and the
// function containing it, then decompiles functions that look promising (small
// bodies touching both +0x44 and +0x48).

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.lang.OperandType;
import java.util.*;

public class ghidra_find_font_lookup extends GhidraScript {

    public void run() throws Exception {
        Listing listing = currentProgram.getListing();
        FunctionManager fm = currentProgram.getFunctionManager();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        StringBuilder sb = new StringBuilder();
        // collect candidate functions
        Map<Function,Set<Integer>> fOff = new LinkedHashMap<Function,Set<Integer>>();
        InstructionIterator it = listing.getInstructions(true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Instruction ins = it.next();
            for (int k = 0; k < ins.getNumOperands(); k++) {
                OperandType t = ins.getOperandType(k);
                Object[] objs = ins.getOpObjects(k);
                for (Object o : objs) {
                    if (o instanceof Scalar) {
                        long v = ((Scalar) o).getValue();
                        if (v == 0x48 || v == 0x44 || v == 0x3c || v == 0x38) {
                            Address addr = ins.getAddress();
                            Function f = fm.getFunctionContaining(addr);
                            if (f != null) {
                                Set<Integer> s = fOff.get(f);
                                if (s == null) { s = new TreeSet<Integer>(); fOff.put(f, s); }
                                s.add((int) v);
                                sb.append(String.format("  %-40s off=0x%x @0x%s : %s%n",
                                    f.getName(), v, addr, ins.toString()));
                            }
                        }
                    }
                }
            }
        }
        // decompile functions touching both 0x44 and 0x48 (the hash-table lookup)
        for (Map.Entry<Function,Set<Integer>> e : fOff.entrySet()) {
            Set<Integer> s = e.getValue();
            if (s.contains(0x44) && s.contains(0x48)) {
                Function f = e.getKey();
                DecompileResults res = ifc.decompileFunction(f, 60, monitor);
                sb.append("\n==== LOOKUP CANDIDATE: ").append(f.getName())
                  .append(" @0x").append(Long.toHexString(f.getEntryPoint().getOffset()))
                  .append(" offsets=").append(s).append(" ====\n");
                if (res.decompileCompleted()) sb.append(res.getDecompiledFunction().getC());
                else sb.append("(decompile failed)");
                sb.append("\n");
            }
        }
        ifc.dispose();
        print(sb.toString());
    }
}

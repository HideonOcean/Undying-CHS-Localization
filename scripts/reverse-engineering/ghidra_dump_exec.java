// ghidra_dump_exec.java
// Ghidra headless postscript: dump disassembly of every function whose Ghidra
// name matches a prefix/suffix set, plus specific addresses passed as args.
// Used to lay out the UFont/Canvas text pipeline (exec*, Wrapped*, RemapChar,
// GetCharExtent, DrawText, TextSize).
//
// Usage:  -postScript ghidra_dump_exec.java 0x10366d30 exec Draw Wrapped Text Font StrLen

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.SourceType;

import java.util.*;

public class ghidra_dump_exec extends GhidraScript {

    private StringBuilder sb = new StringBuilder();
    private void out(String s) { sb.append(s).append("\n"); }

    private void dumpFunction(Function f, String tag) {
        out("");
        out("==== " + tag + " :: " + f.getName() + " @ 0x"
            + Long.toHexString(f.getEntryPoint().getOffset()) + " ====");
        long max = f.getBody().getMaxAddress().getOffset();
        Iterator<Instruction> insIt = currentProgram.getListing().getInstructions(f.getEntryPoint(), true);
        int n = 0;
        while (insIt.hasNext()) {
            Instruction ins = insIt.next();
            if (ins.getAddress().getOffset() > max) break;
            out(String.format("    0x%08X  %s", ins.getAddress().getOffset(), ins.toString()));
            if (++n > 4000) { out("    ... [truncated at 4000 ins]"); break; }
        }
        if (n == 0) out("    (no instructions)");
    }

    public void run() throws Exception {
        out("======================================================================");
        out("PROGRAM: " + currentProgram.getName());

        // explicit addresses first
        for (String a : getScriptArgs()) {
            if (!a.startsWith("0x")) continue;
            try {
                Address ad = currentProgram.getAddressFactory().getDefaultAddressSpace()
                    .getAddress(a.substring(2));
                Function f = currentProgram.getFunctionManager().getFunctionAt(ad);
                if (f == null) f = currentProgram.getFunctionManager().getFunctionContaining(ad);
                if (f != null) dumpFunction(f, "addr:" + a);
                else out("(no function at " + a + ")");
            } catch (Exception e) { out("(bad addr " + a + ")"); }
        }

        // then name prefixes/suffixes
        List<String> pats = new ArrayList<String>();
        for (String a : getScriptArgs()) {
            if (!a.startsWith("0x")) pats.add(a.toLowerCase());
        }
        if (pats.isEmpty()) {
            pats.add("exec");
            pats.add("wrapped");
        }
        List<Function> hits = new ArrayList<Function>();
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        while (it.hasNext()) {
            Function f = it.next();
            String n = f.getName().toLowerCase();
            for (String p : pats) {
                if (n.contains(p)) { hits.add(f); break; }
            }
        }
        out("matched " + hits.size() + " functions by name patterns: " + pats);
        for (Function f : hits) dumpFunction(f, "name");

        out("");
        out("[END] " + currentProgram.getName());
        print(sb.toString());
    }
}

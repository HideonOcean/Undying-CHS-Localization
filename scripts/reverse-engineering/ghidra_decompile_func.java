// ghidra_decompile_func.java
// Ghidra headless postscript: decompile (C output) the function containing each
// given RVA (hex). Prints entry point and the decompiled C listing.
// Usage: -postScript ghidra_decompile_func.java 0x10379c40 [0x10379ee0 ...]

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;

public class ghidra_decompile_func extends GhidraScript {

    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args == null || args.length == 0) {
            print("usage: ghidra_decompile_func.java <rva-hex> [...]\n");
            return;
        }
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        FunctionManager fm = currentProgram.getFunctionManager();
        StringBuilder sb = new StringBuilder();
        for (String a : args) {
            String clean = a.replace("0x", "").replace("0X", "");
            long addrVal = Long.parseLong(clean, 16);
            Address addr = currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(addrVal);
            Function f = (addr == null) ? null : fm.getFunctionContaining(addr);
            sb.append("==========================================================\n");
            sb.append("PROGRAM: ").append(currentProgram.getName())
              .append("  target: 0x").append(Long.toHexString(addrVal)).append("\n");
            if (f == null) { sb.append("(no enclosing function)\n\n"); continue; }
            sb.append("function: ").append(f.getName())
              .append("  entry: 0x").append(Long.toHexString(f.getEntryPoint().getOffset()))
              .append("  body: 0x").append(Long.toHexString(f.getBody().getMinAddress().getOffset()))
              .append("..0x").append(Long.toHexString(f.getBody().getMaxAddress().getOffset())).append("\n");
            DecompileResults res = ifc.decompileFunction(f, 60, monitor);
            if (res.decompileCompleted()) {
                sb.append(res.getDecompiledFunction().getC());
            } else {
                sb.append("(decompile failed)");
            }
            sb.append("\n");
        }
        ifc.dispose();
        print(sb.toString());
    }
}

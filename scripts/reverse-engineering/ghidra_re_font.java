// ghidra_re_font.java
// Ghidra headless postscript for Undying font RE.
// 1) Decompile functions containing each RVA in temp/ghidra_funcs.txt (hex per line).
// 2) Find defined string literals containing any substring in temp/ghidra_strings.txt
//    (one per line), list their addresses, and decompile every function that
//    references them.
// Input files are read from an absolute path (works regardless of cwd).

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.*;
import java.nio.charset.Charset;
import java.util.*;

public class ghidra_re_font extends GhidraScript {

    List<String> readLines(String path) throws Exception {
        List<String> out = new ArrayList<String>();
        File f = new File(path);
        if (!f.exists()) return out;
        BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), Charset.forName("UTF-8")));
        String line;
        while ((line = r.readLine()) != null) {
            line = line.trim();
            if (line.length() > 0 && !line.startsWith("#")) out.add(line);
        }
        r.close();
        return out;
    }

    public void run() throws Exception {
        String workDir   = System.getProperty("user.dir");
        String funcsFile = workDir + File.separator + "temp" + File.separator + "ghidra_funcs.txt";
        String strsFile  = workDir + File.separator + "temp" + File.separator + "ghidra_strings.txt";
        List<String> funcs = readLines(funcsFile);
        List<String> strs  = readLines(strsFile);
        if (funcs.isEmpty() && strs.isEmpty()) {
            print("nothing to do: ghidra_funcs.txt and ghidra_strings.txt both empty/missing\n");
            return;
        }
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        FunctionManager fm = currentProgram.getFunctionManager();
        Listing listing = currentProgram.getListing();
        StringBuilder sb = new StringBuilder();

        for (String h : funcs) {
            String clean = h.replace("0x", "").replace("0X", "");
            long addrVal;
            try { addrVal = Long.parseLong(clean, 16); }
            catch (Exception e) { sb.append("(bad address: ").append(h).append(")\n"); continue; }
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
            if (res.decompileCompleted()) sb.append(res.getDecompiledFunction().getC());
            else sb.append("(decompile failed)");
            sb.append("\n");
        }

        for (String sub : strs) {
            sb.append("\n==== search: ").append(sub).append("\n");
            DataIterator it = listing.getDefinedData(true);
            while (it.hasNext() && !monitor.isCancelled()) {
                Data d = it.next();
                String val = null;
                if (d.getDataType().getName().equals("string") || d.getDataType().getName().equals("unicode")) {
                    Object o = d.getValue();
                    if (o instanceof String) val = (String) o;
                }
                if (val == null || !val.contains(sub)) continue;
                sb.append("  string @ ").append(d.getAddress()).append(" : ").append(val).append("\n");
                ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(d.getAddress());
                while (refs.hasNext()) {
                    Reference r = refs.next();
                    Address from = r.getFromAddress();
                    Function f = fm.getFunctionContaining(from);
                    sb.append("    xref from 0x").append(Long.toHexString(from.getOffset()));
                    if (f != null) {
                        sb.append(" in ").append(f.getName())
                          .append(" @0x").append(Long.toHexString(f.getEntryPoint().getOffset()));
                        DecompileResults res = ifc.decompileFunction(f, 60, monitor);
                        if (res.decompileCompleted()) {
                            sb.append("\n---\n").append(res.getDecompiledFunction().getC()).append("\n---\n");
                        }
                    }
                    sb.append("\n");
                }
            }
        }
        ifc.dispose();
        print(sb.toString());
    }
}

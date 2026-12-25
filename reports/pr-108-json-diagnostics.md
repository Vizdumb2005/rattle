# Pull Request Review: Rattle Structured Diagnostics for AI Agents

**Date of review:** 25 December 2026  
**Recommended pull request:** [anthropics/rattle#108](https://github.com/anthropics/rattle/pull/108)  
**Title:** Emit structured diagnostics from single builds  
**Author:** shutu-hub  
**Decision:** Best open pull request for the first change to bring into `Vizdumb2005/rattle`

## 1. Why this pull request is the first pick

Your stated goal is to turn Rattle into a language built for AI. The first need is a clear boundary between the language tools and the AI agents that use them.

Pull request #108 gives coding agents a machine-readable build result. It adds `rattle build --diagnostic-format json`. The compiler writes one JSON document to standard output. It contains a version, an error count, diagnostic categories, messages, exact source byte ranges, and macro expansion locations. The normal human-readable messages still go to standard error.

This is a small change to an existing compiler path. It has one commit and changes 9 files (+229 lines, -34 lines). It does not add a dependency, a server, or a new proof tool. It turns data that the compiler already has into an interface that an AI agent can use without parsing terminal text.

PR #108 is the best **first** merge for this goal. PR #1706, an automatic proof synthesis tool, is the strongest runner-up. Section 9 compares them.

## 2. State of your fork

### After the merge (25 December 2026)

All six recommended picks are merged into `Vizdumb2005/rattle` `main` from a GitHub Codespace. The branch starts at the initial release commit and is now ahead of `anthropics/main` by the six merge commits and this report commit. No unresolved Git conflict remains. Section 14 lists the merge commits, the cleanup of the accidental #1540 patch file, and the checks that ran.

### Original review state (before the merge)

I checked the GitHub history of `Vizdumb2005/rattle` before the merge:

- The fork's default branch is `main`.
- It had one commit: `3237c1496bb7566637d2bacf51c67d8c984d4e56`, "Initial release", dated 17 December 2026.
- GitHub compared `anthropics:main...Vizdumb2005:main` as **identical**.
- It was 0 commits ahead and 0 commits behind the parent repository.

At that time there were **no fork-only commits to assess**. The fork was an exact copy of the parent repository at its initial release. All useful work had to come from the open pull request branches on the parent repository, or from new work in the fork.

## 3. Pull request metadata and review status

| Item | Value |
|---|---|
| Repository | `anthropics/rattle` |
| Pull request | #108 |
| URL | https://github.com/anthropics/rattle/pull/108 |
| State | Open; not a draft; not merged |
| Author | shutu-hub |
| Base branch | `anthropics:main` at `3237c1496bb7566637d2bacf51c67d8c984d4e56` |
| Head branch | `shutu-hub:feat/build-structured-diagnostics` at `679e8d94b6f693d2bf95bf0aa2a269dcab24c34a` |
| Created | 19 December 2026, 07:35:39 UTC |
| Last updated | 19 December 2026, 07:35:50 UTC |
| Commits | 1 |
| Files changed | 9 |
| Lines changed | +229 / -34 |
| Merge conflict | None reported (`mergeable: true`) |
| Merge state | Blocked |
| Human reviews | 0 |
| Human review comments | 0 |
| Conversation comments | 1; automatic Claude Approvals bot comment |
| Approval status | Claude Approvals reports `action_required`: 0 of 2 required human approvals |
| Related issue | #64, "Stop Parsing Terminal Text: A Machine-Readable Diagnostic Interface for AI Agents" |

The only check on the PR head is **Claude Approvals**. It requires two human approvals from people with write access. This is why the PR is blocked even though it has no reported conflict.

The parent README says the project is a research preview, is not maintained, and is not accepting contributions. Do not expect the upstream project to merge this PR. Treat it as a patch to review and carry in your own fork.

### Verification evidence

The PR description links a workflow run in the author's fork:  
https://github.com/shutu-hub/rattle/actions/runs/50456643530

The page shows the run as completed successfully. The run page names commit `655f35c`, while the PR head is `679e8d9`. Before relying on that result, check that the tested tree matches the PR head.

The PR diff adds no test files. The author says the following were checked with a rebuilt compiler:

- Syntax errors
- Type errors
- Unicode macro expansions
- Quoted file names
- A missing input
- Successful builds
- JSON parsing of the output
- Default terminal output and exit status compared with the stock compiler

I reviewed the code and metadata. I did not build or run the compiler in your workspace.

## 4. What problem it solves

AI agents usually read compiler errors from terminal text. That text is designed for people. It can contain nested notes, source excerpts, colour, and several messages. An agent must guess which part is the file name, the category, and the location.

Issue #64 asks for an optional structured interface for Rattle and AnTT. It proposes fields such as an error code, category, location, proof context, proof goal, severity, status, and suggested action. It also asks whether Rattle and AnTT should share a schema.

PR #108 implements a limited part of that request for the Rattle build command. It does not implement the whole issue. It gives agents a stable error channel for normal compilation, while keeping the terminal interface unchanged.

## 5. User-facing behaviour

### Command

```bash
rattle build --diagnostic-format json ...
```

The flag accepts `json` or `text`. The default is `text`, which keeps the old behaviour.

### Scope rules

- The flag works only with the `build` step.
- It does not work with `--incremental` or `--watch`.
- Other steps get the text error: `error: --diagnostic-format needs a single build`.
- An invalid format value gets: `error: --diagnostic-format takes text or json`.

This restriction matters for agents that keep one compiler process open and send many edits. Those agents cannot use this JSON mode through the incremental interface. They must start a fresh single build for each JSON report.

### Output channels

- On success, standard output gets one JSON document with no diagnostics and exit status 0.
- On a compiler error, standard output gets one JSON document; standard error still gets the normal terminal message; the build still exits as a failure.
- On an error that has no structured compiler diagnostic, the output uses `kind: "build"`, puts the original text in `message`, and sets `location` to `null`.
- Errors raised while parsing command-line arguments happen before JSON mode is active. For example, an unknown option or a bad `--diagnostic-format` value returns plain text, not JSON.

## 6. JSON v1 output layout

The JSON layout produced by `render::json_errors` is:

```json
{
  "version": 1,
  "error_count": 2,
  "diagnostics": [
    {
      "severity": "error",
      "kind": "type",
      "message": "error description",
      "location": {
        "file": "path/to/file.rt",
        "start_byte": 123,
        "end_byte": 145
      },
      "macro_expansion": [
        {
          "file": "path/to/macro_source.rt",
          "start_byte": 10,
          "end_byte": 30
        }
      ]
    }
  ]
}
```

### Fields

| Field | Meaning |
|---|---|
| `version` | Schema version. This patch emits version `1`. |
| `error_count` | Total number of diagnostics reported by this result. |
| `diagnostics` | Array of diagnostic objects. |
| `severity` | Always `"error"` in this patch. |
| `kind` | Category string. Values are `syntax`, `resolve`, `type`, `trait`, `borrow`, `elaboration`, `lowering`, `internal`, `compile`, and `build`. |
| `message` | Human-readable error message. |
| `location` | Object with `file`, `start_byte`, and `end_byte`, or `null` when no source location is available. |
| `macro_expansion` | Array of locations in macro expansion order. It is empty when the error did not come from a macro. |

`file` is the module path. Byte positions are zero-based. `start_byte` is inclusive, and `end_byte` is exclusive. The README describes these as UTF-8 byte ranges. An agent must read the source as bytes to turn them into line and column positions.

A successful build emits:

```json
{"version":1,"error_count":0,"diagnostics":[]}
```

A non-diagnostic build failure emits one object with `kind: "build"`, `location: null`, and `macro_expansion: []`.

### Important output limits

- `error_count` is the full length of the error list, but the `diagnostics` array is capped by the compiler's `MAX_PRINTED_ERRORS` limit. If the list is longer than the cap, the count can be greater than the number of array entries. There is no explicit `truncated` field.
- Only errors are represented. There are no warning or informational severities in this patch.
- There is no stable per-error code such as a rule identifier. `kind` is a broad category, not a unique error code.
- The output has no line or column fields, no proof goals, no assumptions, no suggestions, and no verified/unverified status.
- There is no separate schema file or validator. The layout exists only in the renderer and README example.

## 7. File-by-file change map

| File | Status | Change | Purpose |
|---|---|---:|---|
| `rattle/README.md` | Modified | +5 / -0 | Documents the flag, JSON output, byte ranges, and stderr behaviour. |
| `rattle/compiler/cli/rattle/specs/Allows.antt` | Modified | +2 / -0 | Adds permission entries for `build::jobs::export_reported` and `finish_build` to write output. |
| `rattle/compiler/cli/rattle/src/build.rt` | Modified | +13 / -9 | Changes build errors from `String` to `Failure`; passes the JSON flag to the scheduler. |
| `rattle/compiler/cli/rattle/src/build/failure.rt` | Added | +36 / -0 | Stores the normal error text and an optional JSON report; creates the generic `build` report when needed. |
| `rattle/compiler/cli/rattle/src/build/jobs.rt` | Modified | +38 / -12 | Carries structured failures through compile jobs; passes the JSON flag; adds `reported` and `export_reported`. |
| `rattle/compiler/cli/rattle/src/build/schedule.rt` | Modified | +13 / -8 | Stores `Failure` values in the error map and carries the JSON flag through scheduled work. |
| `rattle/compiler/cli/rattle/src/main.rt` | Modified | +24 / -4 | Writes the JSON report to standard output before returning the human-readable error. |
| `rattle/compiler/cli/src/arguments.rt` | Modified | +15 / -0 | Adds the option, its validation, and its single-build restriction. |
| `rattle/compiler/cli/src/render.rt` | Modified | +83 / -1 | Builds the JSON text, maps error kinds, writes locations, and escapes strings. |

Total: **9 files, +229 lines, -34 lines**.

## 8. Design assessment

### Strengths

1. **Directly useful to agents.** JSON on standard output is easier and safer for a tool to consume than terminal text.
2. **Small and focused.** It does not change the language syntax, type system, proof rules, or optimising backend.
3. **Keeps the old interface.** The default path stays text. Existing users and scripts keep their old output.
4. **Uses existing data.** The change carries the existing compiler `Diagnostic` values to the output point. It does not ask the agent to re-parse human text.
5. **Preserves detail.** The report keeps the broad error category, exact byte range, and macro expansion chain.
6. **Keeps output channels separate.** Machine data goes to standard output, and terminal messages go to standard error.
7. **Versioned output.** The `version` field gives future tools a place to detect format changes.
8. **Handles JSON escaping.** The string writer escapes quotes, backslashes, newlines, carriage returns, tabs, and control characters.
9. **Preserves the error path.** Structured failures retain the normal text used by the old terminal path.

### Limits and risks

1. **It covers only part of issue #64.** It does not expose proof goals, hypotheses, proof status, suggestions, warnings, or a common Rattle/AnTT schema.
2. **It excludes the incremental loop.** Agents that watch files or keep a compiler process open cannot use JSON mode with `--incremental` or `--watch`.
3. **Some failures lose structure.** Infrastructure and generic build failures become a `build` kind with the whole old message as text.
4. **The error list can be cut off.** The total count and the length of the returned array can differ. There is no explicit truncation flag.
5. **No permanent tests were added.** The PR relies on the author's validation run. A fork should add regression checks before it depends on this interface.
6. **It changes compiler code and proof allowances.** A fork must rebuild the compiler through the normal bootstrap and check that the permission changes pass the project's checks.
7. **The upstream contribution path is closed in practice.** The README says contributions are not accepted, and the approval gate needs human maintainers. Plan to cherry-pick the commit into your fork, not wait for upstream.

## 9. Why #108 ranks above #1706

The other strong open PR is [#1706, "feat(antt): add antt-synth — automatic proof synthesis tool"](https://github.com/anthropics/rattle/pull/1706), by saadfikri.

| Criterion | #108: JSON diagnostics | #1706: antt-synth |
|---|---|---|
| Direct link to AI use | High. It is an explicit machine interface for coding agents. | Medium now. It automates proof search with heuristics. LLM-assisted tactics are listed only as future work. |
| Change size | 9 files, +229 / -34 | 45 files, +9,982 / -0 |
| Where it lives | Existing compiler CLI and build path | Separate Python tool under `antt/tools/synth/`; no existing code changed |
| New dependencies | No new runtime service | Python package and a separate tool to maintain |
| Verification | Author reports a rebuilt compiler and successful validation workflow | PR reports 335 tests, static checks, and coverage, but says all tests use mocked I/O; the real `antt` integration test is unchecked |
| Agent interface | Produces stable data for agent loops | Solves proof holes and reports results; still calls the `antt` checker |
| Review discussion | One automatic approval-bot comment | One bot comment and one user question about recursive helper proof shapes; no reply shown |
| Merge state | Open, no conflict, blocked by approvals | Open, no conflict, blocked by approvals |

PR #1706 is valuable for Rattle's formal-verification side. Its design says an LLM could help with proof tactics later. But that AI part is not implemented. Its current code is a large standalone heuristic proof tool, and its tests do not prove it against the real AnTT binary. It is a good second track after the agent interface is in place.

PR #108 wins because it improves the feedback loop every AI agent needs: build, read a reliable error, edit, and rebuild.

## 10. Suggested first integration steps for your fork

These steps were written before the merge. The picks are now merged as recorded in section 14. The remaining steps are to verify the merged compiler on a machine with enough memory and add the regression checks listed below.

1. Fetch PR #108 by commit `679e8d94b6f693d2bf95bf0aa2a269dcab24c34a` into a branch in your fork. The fork base matches the PR base, so GitHub reports no conflict. For this merge, I merged `refs/pull/N/head` directly into `main` in a GitHub Codespace.
2. Rebuild with the project's normal bootstrap process. The README warns that a full bootstrap can take hours and needs large memory and disk space.
3. Add regression checks for the cases named in the PR: syntax error, type error, Unicode macro expansion, quoted path, missing input, successful build, generic build failure, and a failure list longer than the output cap.
4. Decide whether your agent loop needs incremental JSON output. If yes, extend the flag to cover incremental mode and add one report object per build.
5. Before advertising an AI-facing compiler interface, add a written schema and test it with a JSON Schema validator. Also consider stable error codes and an explicit `truncated` flag.

## 11. Bottom line

Before this merge, your fork had no custom history. Among the open upstream pull requests reviewed, **#108 is the best first merge for an AI-focused Rattle fork**. It gives agents a direct, versioned, structured view of compiler errors for a small change in the existing build path. It is blocked upstream by human approval rules, not by a reported merge conflict.

As of 25 December 2026, #108, #252, #116, #160, #1540, and #249 are merged into the fork and pushed to `main`. Keep **#1706** as the next candidate on the proof-automation side. Do not treat its future LLM tactic feature as present code.

The merge passed shell syntax checks and the bootstrap scheduler test. I did not run the full compiler bootstrap, the Nix build, or the Rust tests in the 16 GiB Codespace. See section 14.

## 12. Follow-up picks: make setup easier for AI developers

After #108 improves compiler feedback, the next bottleneck is getting a working checker and development environment. These are separate pull requests. They address setup, not diagnostics.

### Second pick: #252, reproducible AnTT checker build

**PR:** https://github.com/anthropics/rattle/pull/252  
**Title:** Fix 181 reproducible checker build  
**Author:** 4lxn  
**State:** Open; 3 commits; 6 files; +131 / -8 lines; no reported conflict; blocked by approvals.  
**Head commit:** `37e1ea4311155225af091dd9fa40ae24c3d519d9`

**Problem it solves:** A new developer or AI agent could not quickly get the same AnTT checker that another machine built. The full bootstrap took 4 to 6 hours. The checker bytes also changed with the checkout path and Cargo home. That made it hard to share a checker or trust a prebuilt one.

**What it changes:**

- Makes the allocator path relative, so the checkout location does not change compiler symbols.
- Maps Cargo home paths to a fixed path in panic messages, so two checkouts produce the same binary.
- Adds `rattle/bootstrap/antt.sh` to build `antt` and `antt-core` directly, with SHA-256 sums.
- Adds a workflow that builds, checks the standard library, and can publish the binaries.
- Documents how to verify and rebuild the checker, and what a matching hash does and does not prove.

**Why it helps AI development:** An agent can start checking AnTT proofs in minutes instead of running a multi-hour bootstrap. A prebuilt checker can be downloaded in seconds and checked with a hash. The same input then gives the same bytes on different machines.

**Reported results from the PR:**

- Cold build with empty Cargo and Rust home: 10 min 31 s, about 6.3 GB peak memory.
- Warm build with an empty `build/`: 9 min 13 s.
- No change: 0.14 s.
- Two clean builds in different folders produced identical files.
- All 2,293 kernel fixtures gave the same stdout, stderr, and exit code as the old checker.

**Limits:**

- x86-64 Linux only.
- It builds the AnTT checker, not the full Rattle compiler. The full Rattle bootstrap still takes hours.
- The author did not run the complete bootstrap with this change. They stopped after stage 0 and source generation, partway through stage 1.
- The new workflow had not run on GitHub when the PR was written.
- A matching hash shows where the checker came from. It does not prove the checker is correct.
- No human review or approval is present.

This is the best next merge after #108 because it is small, it has concrete verification evidence, and it removes a large setup delay for human and AI developers.

### Third pick: #116, Nix builds and limited bootstrap parallelism

**PR:** https://github.com/anthropics/rattle/pull/116  
**Title:** Add Nix builds and bounded bootstrap parallelism  
**Author:** starius  
**State:** Open; 2 commits; 7 files; +465 / -16 lines; blocked by approvals.  
**Head commit:** `2729364e1276d332e34039cc062942d9c316362a`

**Problem it solves:** The toolchain and bootstrap steps are hard to reproduce on another machine. The bootstrap scheduler also wastes worker slots and does not count all compiler jobs against the job limit.

**What it adds:**

- A pinned Nix flake for `nix build .` and `nix develop` on x86-64 Linux.
- Offline Cargo dependencies inside the Nix build.
- A development shell with pinned Rust, Bazel, GCC, Python, Git, ripgrep, GDB, strace, ShellCheck, and other tools.
- Bounded bootstrap jobs, proper interface ordering, worker slot reuse, and failure propagation.
- Scheduling tests for job limits, dependencies, slot reuse, and failures.

**Reported validation:** The author reports a complete five-stage bootstrap with 20 requested jobs. The last two optimized stages matched byte for byte. The scheduling tests run without building Rattle.

**Limits:**

- Requires Nix and x86-64 Linux with AVX2.
- A full bootstrap still takes 4 to 6 hours and about 32 GiB of memory. Nix improves repeatability more than total build time.
- The PR has no human approval yet.

This is a strong later merge for a Linux build farm or an AI agent image. It is more work to review than #252 and does not give a fast standalone checker.

### Ecosystem option: #160, rattlebell package manager

**PR:** https://github.com/anthropics/rattle/pull/160  
**Title:** Rattle has a package manager NOW!!: rattlebell (alpha)  
**Author:** iOSonntag  
**State:** Open; 1 commit; 1 file; +1 / -1 line; blocked by approvals.

**Problem it aims to solve:** Rattle has no package manager, no registry, and no simple way to install a prebuilt compiler toolchain. This project aims to provide `bell init`, `add`, `install`, `build`, `publish`, a manifest, a lockfile, and later `bell toolchain install` for prebuilt compilers.

**Important limit:** The pull request changes only one sentence in the README. The package manager and registry are an external alpha at `rattlebell.com`. The author says the important code will be open-sourced later. The registry does not verify package proofs, and the project is not audited or affiliated with Anthropic.

Treat #160 as an ecosystem pointer and a design discussion. It does not provide code to merge into your fork. It may become useful for AI development when the toolchain installation and proof-verification story is ready.

### Practical order for your fork

1. **#108:** structured compiler diagnostics.
2. **#1540:** stop the AnTT symlink secret leak (security pick below).
3. **#252:** fast, reproducible AnTT checker for a Linux environment.
4. **#249:** much faster interpreter loading for large packed byte arrays (speed pick below).
5. **#116:** Nix-based repeatable development environment and safer bootstrap scheduling.
6. **#160:** watch the external package manager, but do not depend on it yet.

These setup improvements target x86-64 Linux. For local work on this Windows machine, run them in WSL or a Linux container. Native Windows support is a separate, much larger port.

## 13. Significant security and speed picks

### Security pick: #1540, stop the AnTT symlink secret leak

**PR:** https://github.com/anthropics/rattle/pull/1540  
**Title:** Don't quote text through a symlink that is not AnTT (#1517)  
**Author:** vijendramane  
**State:** Open; 1 commit; blocked by approvals; no human reviews.  
**Head commit:** `4213ef02a920d6820f1428f21f4db2087764db70`  
**Related issue:** https://github.com/anthropics/rattle/issues/1517

**Problem it solves:** AnTT lets a module file in `src/` be a symbolic link to a file anywhere on the machine. A symbolic link is a file that points to another file. If the target is not AnTT code, the parse error quotes the first word of that target. `antt report` also puts it in a JSON field named `begins`.

An attacker can put a link such as `src/Token.antt -> /some/secret` in a pull request. When CI runs `antt check .` on that pull request, the diagnostic can print the first word of the secret back to the attacker. Issue #1517 showed that this can expose whole private keys, API tokens, `.pgpass` lines, `.npmrc` tokens, and JWT-shaped values. The issue also reported the same text in `antt lsp` diagnostics.

**Why this is significant security work:** It fixes a direct path from untrusted input to secret disclosure. This matters more when an AI agent checks code and returns the result to a user or another agent. A normal error message should not become a file-read channel.

**What the patch changes:**

- Adds `project::module_text`. It reads a module file and checks whether the path itself is a symbolic link.
- If the file is reached through a link and the text does not parse as AnTT, it returns a fixed error message. The message contains none of the target text.
- Links to valid AnTT files still work, as required by the repository's own libraries.
- Parses the linked text on a separate large-stack thread, so deep nesting does not overflow the stack.
- Uses this reader when modules load, by `antt check FILE`, and by `antt report FILE`.
- Adds a unit test with a fake token behind a link. It checks that the token text does not appear in the error. The PR also reports that plain files and valid AnTT links still work.

**Reported verification:** The author built the checker and reproduced the issue. They report that `antt check` and `antt report` no longer printed a test token or private key, including through a linked folder. They also report that checking `antt/lib` still passed. The author could not run the new unit test locally because building the test binary ran out of memory.

**Things to fix before taking this patch:**

1. **Remove the extra patch file.** The pull request also adds `fix-1517-symlink-leak.patch` at the repository root. It is a duplicate copy of the diff. Remove it from the cherry-pick.
2. **Run the new test in CI.** The author did not run it locally. This is important for a security fix.
3. **Check the LSP path.** The issue names `antt lsp`. The PR description lists module loading, `antt check FILE`, and `antt report FILE`, but does not list an LSP test.
4. **Guard the Unix-only test on Windows.** The test calls `std::os::unix::fs::symlink`. It fits the x86-64 Linux target, but it needs a platform guard if the test suite runs on Windows.

The real source and test change is 3 files, about +71 / -4 lines. The other 132 added lines are the stray patch file.

**Limits:** This is a targeted privacy fix, not a sandbox. Plain files that are not links still quote their own text on parse errors. Valid AnTT text behind a link is still accepted. A linked target could still be read if it is valid AnTT code. Do not treat this as permission to run untrusted code.

### Speed pick: #249, much faster interpreter loading for packed byte arrays

**PR:** https://github.com/anthropics/rattle/pull/249  
**Title:** interpreter: evaluate cold 1 MiB packed byte-array statics 45.57× faster with 81.2% lower peak RSS  
**Author:** woahwhattheheck  
**State:** Open; 2 commits; 2 files; +130 / -5 lines; no reported conflict; blocked by approvals; no human reviews.  
**Head commit:** `a602c33b055e41e6a39a27d1e1af31b3a52eaec0`

**Problem it solves:** When the Rattle interpreter lazily initializes a large packed `[u8; N]` static, it expands every byte into a full interpreter value. It then encodes each value back into one byte. This costs much time and memory for large byte arrays.

**What the patch changes:**

- Adds a guarded fast path in `rattle/compiler/interpreter/src/machine/statics.rt`.
- If the initializer is already the packed byte form of a nonempty `u8` array, the path builds the byte buffer directly.
- The guard checks the value kind, destination type, array element type, exact length, byte size, and element limit.
- Other shapes use the old general path. Existing permissions, allocation limits, lazy caching, and read-only behavior stay in place.
- Adds interpreter tests for exact values, the element limit, and the fall-through path that preserves read-only lazy statics.

**Measured results from the PR:**

| Packed byte array | Reported speedup |
|---|---:|
| 4 KiB | 25.92× |
| 64 KiB | 40.73× |
| 1 MiB | 45.57× |

For the 1 MiB case, reported time fell from 884.370 ms to 19.677 ms and peak memory fell from 81,152 KiB to 15,272 KiB.

For the 1 MiB case, the patch was faster and used less peak memory in all 11 paired trials. The separate 64 KiB reuse workload was 8.97× faster. All 44 output pairs matched.

The native interpreter suite passed 122/122 on stock code and 123/123 with the patch. After the reviewer asked for a fall-through test, the author reported 124/124 on both trees.

**Why it helps AI development:** AI agents often run test programs in the interpreter. Programs with large embedded test data or byte constants can start much faster and use much less memory. On this workload, a cold 1 MiB static drops from about 0.9 seconds to about 20 milliseconds, with about 5 times lower peak memory.

**Limits:**

- This speeds the interpreter when it initializes a specific kind of packed `u8` array static. It does not make all Rattle programs 45 times faster.
- It does not change the speed of compiled programs.
- The gain comes from replacing per-byte interpreter objects with a direct byte buffer, so it applies only when the guarded representation is present.
- The PR has no human approval.

This is a strong, well-measured change with a small diff. It targets interpreter startup, not compile speed.

## 14. Merge status in your fork

I merged all six picks into `Vizdumb2005/rattle` `main` in a GitHub Codespace with 4 cores, 16 GB RAM, and 32 GB storage. The starting commit was `3237c1496bb7566637d2bacf51c67d8c984d4e56`. I merged each upstream PR head with `git merge --no-ff` and pushed the result.

### Merged picks

| Pick | Purpose | Upstream head | Fork merge commit | Result |
|---|---|---|---|---|
| #108 | Structured JSON build diagnostics | `679e8d94b6f693d2bf95bf0aa2a269dcab24c34a` | `80d0bb815dcccf8e7a6f90f1db5a76ba21d10673` | Clean merge |
| #249 | Faster packed byte-array statics in the interpreter | `a602c33b055e41e6a39a27d1e1af31b3a52eaec0` | `ce1848506c42023d030a84294359f0bae8191011` | Clean merge |
| #252 | Reproducible AnTT checker build and CI job | `37e1ea4311155225af091dd9fa40ae24c3d519d9` | `08ef52832e677a119ad2ff07749f24f191d625df` | Clean merge |
| #116 | Nix builds and bounded bootstrap parallelism | `2729364e1276d332e34039cc062942d9c316362a` | `61ac941fc3357d1c0971e9ffdd383576d38bc474` | Auto-merged; combined script checked |
| #160 | Link the rattlebell community package manager | `7774d2b4eb290bb7768dc0479ce45d31d812e0ce` | `370dc87f49fc6f4fa180cd95746415297963c113` | Clean merge |
| #1540 | Block secret text leaks through AnTT symlinks | `4213ef02a920d6820f1428f21f4db2087764db70` | `d72c09847f648d9526fd715fc3534ce421611a26` | Merged; stray patch file removed |

### Conflict handling

No manual conflict edits were needed. Git auto-merged three overlaps:

- **`rattle/bootstrap/steps.sh` from #252 and #116:** I checked the combined code. `build_antt` keeps the package argument, relative allocator link, and lock-file checks from #252. The worker pool, dependency barriers, slot reuse, failure handling, and job-limit checks from #116 remain in place. Calls to `build_antt antt` and `build_antt antt-core` match the new function signature.
- **`rattle/README.md` from #108 and #116:** Both the JSON diagnostics section and the Nix build section are present.
- **`README.md` from #116 and #160:** Both the Nix quick-start line and the rattlebell alpha note are present.

For #1540, I merged with `--no-commit`, removed the accidental root file `fix-1517-symlink-leak.patch` with `git rm -f`, then committed the merge. The merged tree has only the three intended files: `antt/crates/antt-cli/src/lib.rs`, `antt/crates/antt-elab/src/project.rs`, and `antt/crates/antt-elab/src/session/tree.rs`.

Before this report was added, the six merges changed 25 files with +1,027 / -68 lines from the base commit. The stray patch file is absent.

### Checks run in the Codespace

- `git diff --check 3237c1496..HEAD` passed.
- No conflict markers appeared in any changed file.
- `bash -n rattle/bootstrap.sh rattle/bootstrap/steps.sh rattle/bootstrap/antt.sh rattle/bootstrap/for-musl.sh rattle/bootstrap/check-parallelism.sh` passed.
- `bash rattle/bootstrap/check-parallelism.sh` passed. It tests job limits, interface barriers, slot reuse, invalid job counts, and failure status propagation with stand-in tasks.
- `fix-1517-symlink-leak.patch` is absent.

### Checks not run

I did not run a full Rattle bootstrap. The project warns that it can take four to six hours and needs about 32 GiB of memory, which is more than this 16 GiB Codespace. I did not run the Nix build or `nix flake check` because Nix was not installed. I did not run the Cargo or interpreter tests because this Codespace had no Rust toolchain, and the AnTT test from #1540 needs a Rust test build.

Recommended next checks on a machine with enough memory and the pinned toolchain:

1. Run the full bootstrap and build the compiler.
2. Run the AnTT test `a_link_to_text_that_is_not_antt_is_refused_without_quoting_it` from #1540, plus an LSP check for the same leak.
3. Run the native interpreter tests that cover #249.
4. Run `nix flake check` and a Nix build if Nix is available.
5. Test `rattle build --diagnostic-format json` for success and failure cases.

## Sources

- Pull request #108: https://github.com/anthropics/rattle/pull/108
- Pull request #108 patch: https://github.com/anthropics/rattle/pull/108.diff
- Issue #64: https://github.com/anthropics/rattle/issues/64
- Fork comparison: https://github.com/anthropics/rattle/compare/anthropics:main...Vizdumb2005:main
- Fork repository: https://github.com/Vizdumb2005/rattle
- Author's linked validation run: https://github.com/shutu-hub/rattle/actions/runs/50456643530
- Runner-up pull request #1706: https://github.com/anthropics/rattle/pull/1706
- Follow-up pull request #252: https://github.com/anthropics/rattle/pull/252
- Follow-up pull request #116: https://github.com/anthropics/rattle/pull/116
- Package manager pull request #160: https://github.com/anthropics/rattle/pull/160
- Security pull request #1540: https://github.com/anthropics/rattle/pull/1540
- Security issue #1517: https://github.com/anthropics/rattle/issues/1517
- Speed pull request #249: https://github.com/anthropics/rattle/pull/249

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

## 15. Next review round: AI-first development, speed, and security

I searched upstream pull requests again with focus on AI-first development,
speed, and security. I fetched 20 candidate heads into
`refs/remotes/upstream-pr/<number>` and merged each one into the trial branch
`trial-next-round` from fork `main` at
`92d14c42a24d41016b7821e61b6a26884e2f25a8`. All 20 merges completed without
conflicts. The trial merge head is `4d64a817a`. I then fast-forwarded fork
`main` to that merge head before adding the Python compatibility files and this
report section.

### Picks merged

| PR | Focus | Change | Upstream head | Merge result |
|---|---|---|---|---|
| #341 | AI/dev | Container quickstart links a prebuilt alternative | `3c3906d7ed11` | Clean merge |
| #104 | AI/dev, security | LSP bounds header lines and rejects duplicate `Content-Length` | `f17766d64787` | Clean merge |
| #331 | AI/dev | Parser edge-case fixes and non-ASCII identifier diagnostics | `66d44066f787` | Clean merge |
| #242 | AI/dev, speed | LSP caches `LineStarts` on `Document` and adds UTF-16 checkpoints | `3712aa116a8b` | Clean merge |
| #111 | AI/dev | LSP removes dot segments from definition URIs | `1e32f1e146f7` | Clean merge |
| #105 | Speed | Exact cofibration leaf-set checks are faster | `af9d5683c914` | Clean merge |
| #382 | Speed | Bootstrap speeds up O3 job planning | `716ae8c8874e` | Clean merge |
| #226 | Speed | Prover finds authored markers by literal suffix | `ce50877dc258` | Clean merge |
| #1165 | Speed | CLI plans crates through resolved dependency positions | `1505ae4e6646` | Clean merge |
| #259 | Speed | Driver avoids rescanning module certainty during `Session::load` | `9f3856e8c07a` | Clean merge |
| #1547 | Speed | Simplify reuses bounded adjacent-word counts | `0e2d9cd2078d` | Clean merge |
| #1629 | Speed | Lower Splicer avoids repeat-history allocation for plain interface writes | `fe75a8523fca` | Clean merge |
| #1611 | Security | DNS rejects aliases with trailing RDATA | `1995e8fc0621` | Clean merge |
| #1460 | Security | `antt-text` keeps shared wire values alive while writing | `b2a077fbd545` | Clean merge |
| #364 | Security | x86-run validates `cmsghdr` bounds directly in `confine.c` | `1af26adf05eb` | Clean merge |
| #153 | Security | Updates `serde_json` to 1.0.157 for RUSTSEC-2026-0649, -0650, -0659 | `6766651c31f6` | Clean merge |
| #1462 | Security | AnTT refuses numbers past `u128::MAX` in two readers | `de207765c0d2` | Clean merge |
| #1467 | Security | `antt-text` refuses numbers past `u64::MAX` in the wire reader | `3ad429c215cb` | Clean merge |
| #211 | Security | x86-model keeps guest writes out of host commands | `6b25a9507db6` | Clean merge |
| #274 | Security | x86-run blocks `TIOCSTI` on a terminal | `acfe871405f4` | Clean merge |

These 20 merges changed 69 files with +1,615 / -139 lines from the previous
fork head. `git diff --check main..trial-next-round` passed. A marker scan found
no `<<<<<<<` or `>>>>>>>` markers in source files; the only `=======` lines
were existing tree-sitter corpus separators.

### Skipped candidates

- **#109 (LSP position clamp):** skipped. It conflicts with #242 in
  `antt/crates/antt-lsp/src/server.rs` after #242 is merged. It needs a manual
  rebase if wanted later.
- **#392 (interpreter eager byte-static speedup):** not fetched or merged in
  this round. It is a candidate for a later round.

### Checks not run for the merge set

I did not run a full Rattle bootstrap, Nix build, or the complete Cargo/Bazel
suites for every merged PR in this round. The WSL environment has about 7.6 GB
RAM, and the project bootstrap needs much more memory and time. At merge time I
only checked that the 20 merges are clean, the combined diff has no whitespace
errors, and no conflict markers were introduced. Targeted checks run later are
recorded in section 17.

## 16. Python package compatibility layer

I added `tools/python-compat/` with two cooperating parts.

### Converter

`python3 -m pyrattle convert SOURCE` reads a Python file, package directory, or
importable module and writes a Rattle Rust-dialect crate. Local Python modules
become Rattle modules with a dynamic `Value` runtime in `src/pyrt.rs`. The
runtime preserves Python-like values: numbers, strings, bytes, lists, tuples,
dicts, sets, objects, and shared mutable containers through `Rc<RefCell<...>>`.
Generated class methods go through `src/dispatch.rs`, and top-level Python
globals become lazy getter functions. Local imports become direct Rattle module
calls. The generated crate includes `BUILD.bazel` and a machine-readable
`compat_report.json` that lists every module, status, and issue with line and
column.

`python3 -m pyrattle bridge` runs a localhost TCP JSON-lines server written in
CPython. Calls into installed Python packages, including packages with C
extensions, go through `pyrt::rpc_call`, `pyrt::rpc_attr`, and handle methods.
JSON values use tags for tuples, sets, non-string-key dicts, bytes, and types.
Python objects that cannot cross JSON become handles; later method calls run
on the same object in the bridge process. The bridge binds only to loopback
and has an optional `--allow-prefix` module allow-list. It has no
authentication, so it must not be exposed to a network.

The converter reports unsupported constructs instead of hiding them. Examples:
`try`/`except`, `lambda`, `yield`, `match`, `with` enter/exit calls, ignored
decorators, properties, `classmethod`, mutable default arguments, and very
large integers. Modules with any issue get status `partial` in the report.

Example commands:

```bash
python3 -m pyrattle convert examples/pycalc -o /tmp/pycalc_rattle --bin --crate-name pycalc
python3 -m pyrattle bridge --port 7878 --allow-prefix math --allow-prefix collections
```

See `tools/python-compat/README.md` for the full command reference, output
layout, supported features, limits, bridge protocol, and security notes.

### Checks run

- Python unit tests: `python3 -m unittest discover -s tests -v` in WSL with
  Python 3.13.12. All 6 tests passed: bridge ping/call/method/allow-list,
  package conversion, script conversion, report generation, missing source,
  and partial-conversion issues.
- Converted `tools/python-compat/examples/pycalc` to a binary crate and compiled
  it with the prebuilt unofficial Rattle compiler
  (`oh-meh/rattle-unofficial-build` release `3237c14-1`, binary at
  `/home/viren/tools/rattle/bin/rattle`) on x86-64 Linux with
  `--unproved --library-crates core,os,access,heap,global,alloc,std`. The
  build succeeded. With the bridge running on port 17878, the program printed:

  ```text
  add 5
  mul 20
  fact 120
  norm 5
  describe 5
  distance 5
  ```

- Converted `tools/python-compat/examples/features.py` and ran it after the
  same `--unproved` compile. It uses a dataclass, class inheritance, default
  and keyword arguments, `*args`/`**kwargs`, lists, dicts, slices, string
  methods, comprehensions, builtins, and an f-string. Observed output:

  ```text
  dataclass 25 5 3 2
  inherit Rex speaks Rex barks Mia speaks
  total 6 12
  greet hello Ada! hello Ada?
  list [1, 2, 3, 4] 4 1 4 [2, 3] [4, 3, 2, 1]
  dict {'a': 1, 'b': 2, 'c': 3} 1 9 ['a', 'b', 'c']
  str HELLO hexxo b bcd
  comp [1, 9, 25] {0: 0, 1: 1, 2: 4}
  builtins 6 1 3 [1, 2, 3]
  fstring 3+4=25
  bool True False True True
  ```

- Converted and ran `tools/python-compat/examples/bridge_demo.py` with the
  bridge on port 17880. It called `collections.Counter`, kept the returned
  object as a handle, called `most_common`, and read `math.sqrt` and `math.pi`:

  ```text
  top [('a', 2)]
  sqrt 5
  pi 3.141592653589793
  ```

- `git diff --check` passed for the merged upstream set. The converter tests
  also passed after the final README and source cleanup edits.

### Checks not run for Python compatibility

- I did not run a full Rattle bootstrap or proof build. All generated crates
  were compiled with `--unproved` and the prebuilt x86-64 Linux compiler, so no
  proof theorem covers them.
- I did not run the Nix build, the full Cargo/Bazel test suites for the 20
  merged PRs, or Windows bridge tests.
- I did not batch-convert real PyPI packages. The examples cover the main
  converter paths and bridge handle path, not every package pattern.
- Partial features such as `try`/`except` handlers, properties, and `lambda`
  are documented as limits; they were not tested as working semantics.

## 17. Current state

The 20 upstream picks are merged on fork `main` at merge head `4d64a817a`.
The Python compatibility tool, examples, tests, README, and this report update
are in the next commit on fork `main`. On 26 December 2026 I ran targeted checks
for the merged PRs on WSL Linux (7.6 GiB RAM) with pinned Rust nightly
`nightly-2026-08-15`, Bazel 9.3.1, and the prebuilt Rattle compiler from
`3237c14`. On 29 December 2026 I also built the merged compiler from source and
ran compiler-source tests on a GitHub Actions `ubuntu-latest` runner (4 vCPU,
16 GiB RAM, about 85 GiB free disk). The Codespace lifecycle commands did not
run without an attached client, so this validation used the Actions runner
instead. The targeted checks passed. The full validation run below found failures in the
Cargo suites, Bazel suite, proof build, and Nix install check; I did not change
source code.

### Targeted checks

| PR | Check | Result |
|---|---|---|
| #153 | `cargo tree -p antt-lsp -i serde_json`; `cargo test --locked -p antt-lsp` | `serde_json v1.0.157` resolved; 28 LSP tests passed |
| #104, #111, #242 | `cargo test --locked -p antt-lsp` | 28 tests passed, including framing duplicate/overlong headers, URI dot-segment removal, and UTF-16 position/caching tests |
| #1462 | `antt-bytes` tests; `antt-values` tests; `antt-core` forged test `forged::a_damaged_file_is_not_passed_over` | 14 `antt-bytes` tests passed; `antt-values` had 11 unit, 26 machine, 2 places, and 4 doc tests pass; 1 targeted `antt-core` test passed (38 filtered out) |
| #1467, #1460 | `cargo test --locked -p antt-text` | 164 library tests, 28 scratch-id tests, 309 door tests, 1 `every_list`, 2 `two_kernels`, and 4 doc tests passed, including u64 wire limit and shared-value lifetime tests |
| #1611 | `bazelisk test //library/std/tests/system/dns:messages_test`, `messages.baseline_test`, `server_test`, `server.baseline_test` | 4 tests passed with Bazel 9.3.1; the build used 38 actions and the prebuilt compiler |
| #105 | `cargo test --locked -p antt-judge` at opt-level 1 | 22 unit, 2 cheap, 29 door, 2 rules_typed, 32 runs, and 1 sessions tests passed (88 total). An opt-level 0 fallback build had 2 false stack-limit failures in door tests because those tests use a 1 MiB stack room; opt-level 1 passed all |
| #274, #364 | Local C harness compiled with `gcc -std=gnu11` against `x86-model/x86-run/confine.c` | `TIOCSTI` is barred on a pty and ignored on a non-terminal; malformed and valid `cmsghdr` bounds cases in `stays` returned the expected results; build and run status 0 |
| #211 | Local shell test for nginx host-pid extraction and doom frame rename with a destination symlink | All cases passed: nginx selects only this run's processes and child; doom replaces the symlink without changing its target. `bash -n` passed for modified shell scripts |
| #341, #382 | `bash -n` on modified bootstrap/container scripts; `bash rattle/bootstrap/check-parallelism.sh` | Syntax checks and parallelism scheduling checks passed |
| #331 | `bazel test --define checked=off --jobs=3 //compiler/syntax/tests:syntax_tests_run //tests/language/parser_regressions:parser_regressions_test //tests/errors:dialect/unicode_identifier_test //tests/errors:dialect/unicode_identifier_rt_test //tests/errors:foreign/async_extern_in_body_test //tests/errors:items/ghost_in_body_test //tests/errors:items/safe_fn_in_body_test //tests/errors:items/safe_static_in_body_test` | 8 of 8 tests passed on the compiler built from the merged source; `syntax_tests_run` took 10.2s and the other 7 tests took 0.0s each |
| #259 | `bazel test --define checked=off --jobs=3 //compiler/driver/tests/... //compiler/driver/files/tests/...` | 2 of 2 tests passed (`driver_tests_run`, `files_tests_run`); 996 actions, 1096.326s elapsed |
| #1629 | `bazel test --define checked=off --jobs=3 //compiler/encoding/tests:encoding_tests_run` | 1 of 1 test passed |
| #1547 | `bazel test --define checked=off --jobs=3 //compiler/backend/codegen/optimizing/passes/simplify/tests/...` | 42 of 42 tests passed |
| #226, #1165 | `bazel build --define checked=off --jobs=3 //compiler/proving/prover:prover //compiler/cli:cli //compiler/backend/bodies:mir_library` | Build succeeded for all 3 targets; 59 actions, 7.245s elapsed |

The compiler-source validation ran in GitHub Actions run
https://github.com/Vizdumb2005/rattle/actions/runs/52492727094.
A full bootstrap with the prebuilt `3237c14` compiler passed: stages 4 and 5
were equal, and the final `build/rattle` had SHA-256
`f46670270acf2b152b445e72957f89dd605ab7567118740a68f0b74b1a500f91`.
The first run (51963519697) failed before running tests because Bazel 9 does not
accept `--local_ram_resources`; after I removed that option and made the job
return a failing status on any test failure, the second run passed. The job took
58m42s from start to finish and used `--define checked=off --jobs=3`.

The targeted C and shell harnesses were temporary checks outside the repository.
`gcc -std=gnu11 -D_GNU_SOURCE -fsyntax-only -Wall -Wextra` on
`x86-model/x86-run/confine.c` reported no compiler errors.

For #1611, the first Bazel attempts crashed WSL during analysis when the host
C: drive filled from `pagefile.sys` expansion. Capping WSL at 3 GiB and the Bazel
JVM heap at 768 MB let the build complete; `//library/std/tests/system/dns:messages`
is a binary target, so I ran its generated test targets separately.

### Full validation run (29 December 2026)

I ran the full suites on GitHub Actions `ubuntu-latest` (4 vCPU, 16 GiB RAM,
about 122 GiB free disk after runner cleanup, plus swap) on temporary branch
`full-validation-20261229` from fork `main` `eda4d6db`.

Run https://github.com/Vizdumb2005/rattle/actions/runs/52506447771:

| Job | Command | Result |
|---|---|---|
| bootstrap | `JOBS=3 ./bootstrap.sh /tmp/prebuilt/.../rattle` with prebuilt `3237c14` | Passed at 11:37:53Z; artifact `rattle-binary` uploaded |
| proof-build | `bazel test --jobs=4 //compiler:proved //compiler:verdicts` | Failed at 13:59:55Z: 302 tests passed, 5 targets failed to build. 11 functions have goals their tactic did not prove: `theorem-authored-marker_names` (`compiler/proving/prover/src/theorem/authored.rt:141`), `run`, `finish_build`, `build-build`, `build-build_listed`, `build-jobs-impl-Exchange-a-run`, `build-jobs-export`, `build-jobs-impl-Finish-run`, `build-jobs-reported`, `build-schedule-impl-Schedule-a-note_damage`, `build-schedule-impl-Agenda-for-Schedule-a-finish`. Failed targets: `//compiler/proving/prover:prover_test`, `//compiler/driver:driver_test`, `//compiler/cli/bootstrap:bootstrap_verdict_test`, `//compiler/cli/rattle:rattle_verdict_test`, `//compiler/cli/verified:verified_verdict_test` |
| cargo-suite (first attempt) | `cd antt && bash ./devloop.sh` | Failed at 11:05:06Z before Cargo tests: runner default Python failed `paste_back.py --cases` (2 cases wrong, exit status 0) |
| bazel-suite | `bazel test --define checked=off --jobs=4 //...` | Failed at 16:07:28Z: 4097 of 4101 tests passed; 4 targets failed to build, all in `//tests/ffi/callbacks`: `callbacks.baseline_test`, `callbacks.o3_crates_test`, `callbacks.o3_test`, `callbacks_test`. Compiling `tests/ffi/callbacks/callers.c` failed: `tests/ffi/callbacks/callers.c:46:13: error: conflicting types for 'call_once'; have 'void(void *)'`, against `/usr/include/stdlib.h:1195:13: note: previous declaration of 'call_once' with type 'void(once_flag *, void (*)(void))'` |
| nix-build | `nix build . --cores 4 --print-build-logs` | Failed at 15:28:42Z in `installCheckPhase`, after the build itself passed: stages 4 and 5 were equal and `build/rattle` had SHA-256 `fd8d0cbbfe36a38abd82dc7f3051fc7eae84157ded129764c52b91ff9aeb2ee7`. The Nix check runs `"$out/bin/rattle" --help` (`flake.nix:142`), which printed the usage text and exited with code 1. Build phase took 4h23m35s |

Second Cargo workflow run
https://github.com/Vizdumb2005/rattle/actions/runs/52508924728 with Python 3.13:

| Job | Command | Result |
|---|---|---|
| cargo-tests | `cd antt && cargo test --workspace --locked` | Failed at 11:34:37Z after 14m54s compile: 10 tests passed, 2 failed: `fetching_ahead_starts_no_thread_that_the_limit_has_no_room_for` (`crates/antt/tests/cli_address_space_limit.rs:587`) and `the_limit_the_working_thread_refusal_gives_is_enough` (`crates/antt/tests/cli_address_space_limit.rs:138`). Output: `../../lib/src/Algebra.antt: 0 declaration(s) admitted, 0 rejected, 0 with holes; stopped before the end of the file`; `left: Some(1)`, `right: Some(0)` |
| cargo-devloop | `cd antt && bash ./devloop.sh` | Failed at 14:00:44Z: 300 test programs, 1 failed (`antt:cli_address_space_limit`, the same 2 tests). Python self-test `paste_back.py --cases` passed. Test programs took 6477s at pool 2 |

Logs from these jobs were kept temporarily in `results/logs/` on branch
`full-validation-20261229`. The temporary branch and its workflows were
deleted after I recorded these results.

### Checks blocked or not run

- Before this run, the full Cargo and Bazel suites, Nix build, and proof build
  had not been run; the full validation run above records their outcomes.
- The compiler-source checks used `--define checked=off`; the proof build was
  run separately.

## Sources added in this round

- Pull request #341: https://github.com/anthropics/rattle/pull/341
- Pull request #104: https://github.com/anthropics/rattle/pull/104
- Pull request #331: https://github.com/anthropics/rattle/pull/331
- Pull request #242: https://github.com/anthropics/rattle/pull/242
- Pull request #111: https://github.com/anthropics/rattle/pull/111
- Pull request #105: https://github.com/anthropics/rattle/pull/105
- Pull request #382: https://github.com/anthropics/rattle/pull/382
- Pull request #226: https://github.com/anthropics/rattle/pull/226
- Pull request #1165: https://github.com/anthropics/rattle/pull/1165
- Pull request #259: https://github.com/anthropics/rattle/pull/259
- Pull request #1547: https://github.com/anthropics/rattle/pull/1547
- Pull request #1629: https://github.com/anthropics/rattle/pull/1629
- Pull request #1611: https://github.com/anthropics/rattle/pull/1611
- Pull request #1460: https://github.com/anthropics/rattle/pull/1460
- Pull request #364: https://github.com/anthropics/rattle/pull/364
- Pull request #153: https://github.com/anthropics/rattle/pull/153
- Pull request #1462: https://github.com/anthropics/rattle/pull/1462
- Pull request #1467: https://github.com/anthropics/rattle/pull/1467
- Pull request #211: https://github.com/anthropics/rattle/pull/211
- Pull request #274: https://github.com/anthropics/rattle/pull/274
- Skipped pull request #109: https://github.com/anthropics/rattle/pull/109
- Not fetched pull request #392: https://github.com/anthropics/rattle/pull/392
- Prebuilt compiler used for local checks: https://github.com/oh-meh/rattle-unofficial-build/releases/tag/3237c14-1
- Compiler validation workflow run: https://github.com/Vizdumb2005/rattle/actions/runs/52492727094

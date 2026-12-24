# xterm for the native daemon

The native terminal worker and daemon compile xterm.js from its TypeScript sources,
because one of the npm packages' webpack bundles crashed during native
initialisation. `make porffor-xterm` compiles these files to JavaScript, and the
Makefile aliases `@xterm/headless`, `@xterm/addon-serialize` and
`@xterm/addon-unicode-graphemes` to the result.

## Layout

- `upstream/`: the vendored tree, generated. Do not edit it by hand: change `local.patch`.
- `scripts/vendor.ts`: rebuilds `upstream/` from an xterm.js clone, or checks it with
  `--check`. It copies the listed files at the pinned commits, rewrites imports to
  relative paths, then applies `local.patch`.
- `headless.ts`, `addon-serialize.ts`, `addon-unicode-graphemes.ts`: the entries.
- `types.ts`: the public type names bound to the implementation classes.

`local.patch` and the comments it adds date from an earlier native compiler, scriptc.
Its rewrites (direct service construction, `Map` handler tables, no parameter
decorators) keep xterm's behaviour under Node except for the limits below. Whether
Porffor needs each of them has not been checked.

## Upstream

| Package | Version | xterm.js commit |
| --- | --- | --- |
| `@xterm/headless` | 6.1.0-beta.334 | `08829c7eb6279dda2a9e86df901353a1a89858ca` |
| `@xterm/addon-unicode-graphemes` | 0.5.0-beta.330 | `08829c7eb6279dda2a9e86df901353a1a89858ca` |
| `@xterm/addon-serialize` | 0.14.0 | `f447274f430fd22513f6adbf9862d19524471c04` |

The commits are the `commit` fields of the installed packages' `package.json`. Every source in
the headless bundle's source map (`sourcesContent`) is byte-identical to that commit, and the
serialize addon's shipped `src/SerializeAddon.ts` is identical to its commit. Type-only modules
(`*/Types.ts`, `data/EscapeSequences.ts`, the typings) are not in the source maps and come from
the same commits. The serialize addon uses `src/browser/Types.ts` and `src/common/Color.ts` from
the headless commit: between the two commits they differ only in imports, types, a `parseInt`
radix and a `transparent` keyword, none on the path the addon takes.

## Limits

- `terminal.options.x = value` (a property write on the options object) stores the value without
  validation, change event or the constructor-only check. Use `terminal.options = { x: value }`.
  Nothing in Paseo writes options.
- An addon disposed directly (`addon.dispose()`) stays registered and is disposed again when the
  terminal is disposed. Paseo never disposes addons directly.
- `SerializeAddon.serializeAsHTML({ onlySelection: true })` throws a `TypeError`, as it does
  under Node for a headless terminal.
- Not compiled or tested natively: anything outside Paseo's use, in particular `registerMarker`,
  decorations, `serializeAsHTML`, OSC 52, kitty keyboard and image protocols, async parser
  handlers, and the `logger` option.

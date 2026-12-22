---
name: svelte
description: Best practices for Svelte 5 and SvelteKit 2.9+ development. Use when writing Svelte components, using runes ($state, $derived, $effect, $props), creating SvelteKit routes, working with load functions, form actions, or when the user mentions Svelte, SvelteKit, .svelte files, or runes.
---

# Svelte 5 & SvelteKit 2.9+ Development

## References

- Read `~/llmfiles/skills/svelte/references/sveltekit.md` when writing routes, load functions, form actions, API endpoints or hooks, importing from `$app/*` or `@sveltejs/kit`, or running dev/build/check commands.
- Read `~/llmfiles/skills/svelte/references/components.md` when passing snippets as props or typing component props with TypeScript.

## Rune Traps

- **Destructuring breaks reactivity.** `let { name } = person;` loses it, so read `person.name` directly.
- **`$state` makes arrays and objects deep proxies.** Pass `$state.snapshot(value)` to external APIs. Use `$state.raw()` for data you only ever reassign.
- **`$derived` is side-effect free.** Use `$derived.by(() => { ... })` when the logic needs a block.
- **`$effect` is not for state synchronization.** Use `$derived`. Keep `$effect` for DOM work, canvas, third-party libraries and network requests, and return a cleanup function.
- **Never update `$state` an effect reads.** `$effect(() => { count = count + 1; })` loops forever.
- **Two-way binding needs `$bindable()`** in the child: `let { value = $bindable() } = $props();`.

## Svelte 4 Patterns to Avoid

| Svelte 4 (BAD) | Svelte 5 (GOOD) |
|----------------|-----------------|
| `<button on:click={handler}>` | `<button onclick={handler}>` |
| `on:click\|preventDefault\|stopPropagation` | Call `e.preventDefault()` and `e.stopPropagation()` inside the handler |
| `<slot />` (deprecated) | `{@render children?.()}` |

## SvelteKit Pitfalls

- Server load return values must be JSON-serializable. Can't return functions, class instances, or Svelte components. Use universal loads (+page.ts) for non-serializable data.
- Don't mix server-only code in universal files. Use `$lib/server/` for DB connections, secrets. These will error if accidentally imported client-side.

# SvelteKit Reference

## Load Functions

### Universal Load (+page.ts)
```typescript
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, fetch, url }) => {
  const res = await fetch(`/api/items/${params.id}`);
  return { item: await res.json() };
};
```

### Server Load (+page.server.ts)
```typescript
import type { PageServerLoad } from './$types';
import { db } from '$lib/server/db';

export const load: PageServerLoad = async ({ params, cookies, locals }) => {
  const item = await db.items.find(params.id);
  return { item }; // Must be serializable
};
```

Access data in components:
```svelte
<script>
  let { data } = $props();
</script>

<h1>{data.item.name}</h1>
```

## Form Actions

```typescript
// +page.server.ts
import type { Actions } from './$types';
import { fail, redirect } from '@sveltejs/kit';

export const actions: Actions = {
  default: async ({ request, cookies }) => {
    const data = await request.formData();
    const email = data.get('email');

    if (!email) {
      return fail(400, { email, missing: true });
    }

    // Process form...
    redirect(303, '/success');
  }
};
```

A page has either one `default` action or named actions, never both. For named actions, make each name a key and post to it with `action="?/login"`:

```typescript
export const actions: Actions = {
  login: async ({ request }) => { /* ... */ },
  register: async ({ request }) => { /* ... */ }
};
```

```svelte
<script>
  import { enhance } from '$app/forms';
  let { form } = $props();
</script>

<form method="POST" use:enhance>
  <input name="email" value={form?.email ?? ''}>
  {#if form?.missing}
    <p class="error">Email is required</p>
  {/if}
  <button>Submit</button>
</form>
```

## API Endpoints (+server.ts)

```typescript
import type { RequestHandler } from './$types';
import { json, error } from '@sveltejs/kit';

export const GET: RequestHandler = async ({ params, url }) => {
  const item = await db.items.find(params.id);
  if (!item) error(404, 'Not found');
  return json(item);
};

export const POST: RequestHandler = async ({ request }) => {
  const data = await request.json();
  const item = await db.items.create(data);
  return json(item, { status: 201 });
};
```

## Hooks

### Server Hooks (hooks.server.ts)
```typescript
import type { Handle } from '@sveltejs/kit';

export const handle: Handle = async ({ event, resolve }) => {
  // Add to event.locals (accessible in load/actions)
  event.locals.user = await getUser(event.cookies.get('session'));

  const response = await resolve(event);
  response.headers.set('x-custom-header', 'value');
  return response;
};
```

## SvelteKit Imports
```typescript
import { goto, invalidate, invalidateAll } from '$app/navigation';
import { page, navigating } from '$app/state';
import { enhance } from '$app/forms';
import { json, error, redirect, fail } from '@sveltejs/kit';
```

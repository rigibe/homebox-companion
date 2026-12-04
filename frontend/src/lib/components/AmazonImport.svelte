<script lang="ts">
	import { onDestroy } from 'svelte';
	import { SvelteMap, SvelteSet } from 'svelte/reactivity';
	import { request, requestBlobUrl } from '$lib/api/client';
	import type { ReviewItem } from '$lib/types';
	import Button from './Button.svelte';

	type Listing = Pick<
		ReviewItem,
		'name' | 'description' | 'manufacturer' | 'model_number' | 'notes'
	> & {
		images: string[];
		shortened: boolean;
	};

	let {
		onCancel,
		onReview,
	}: { onCancel: () => void; onReview: (item: ReviewItem) => Promise<void> } = $props();
	let link = $state('');
	let listing = $state<Listing>();
	let busy = $state(false);
	let error = $state('');
	const selected = new SvelteSet<string>();
	const files = new SvelteMap<string, File>();
	const failed = new SvelteSet<string>();
	const lifetime = new AbortController();
	onDestroy(() => lifetime.abort());

	async function lookup() {
		busy = true;
		error = '';
		try {
			listing = await request<Listing>('/amazon/lookup', {
				method: 'POST',
				body: JSON.stringify({ url: link }),
				signal: lifetime.signal,
			});
		} catch (cause) {
			if (!lifetime.signal.aborted)
				error = cause instanceof Error ? cause.message : 'Lookup failed. Try again.';
		} finally {
			busy = false;
		}
	}

	function toggle(path: string) {
		if (selected.delete(path)) {
			failed.delete(path);
		} else {
			selected.add(path);
		}
	}

	async function downloadSelected() {
		if (!listing || busy) return;
		busy = true;
		failed.clear();
		try {
			for (const [index, path] of listing.images.entries()) {
				if (lifetime.signal.aborted) return;
				if (!selected.has(path) || files.has(path)) continue;
				try {
					const image = await requestBlobUrl(`/amazon/image?${new URLSearchParams({ path })}`, {
						signal: lifetime.signal,
					});
					try {
						const response = await fetch(image.url, { signal: lifetime.signal });
						const blob = await response.blob();
						files.set(
							path,
							new File([blob], `amazon-product-${index + 1}.jpg`, { type: blob.type })
						);
					} finally {
						image.revoke();
					}
				} catch {
					failed.add(path);
				}
			}
			if (!failed.size) await openReview(true);
		} finally {
			busy = false;
		}
	}

	async function openReview(withImages: boolean) {
		if (!listing || lifetime.signal.aborted) return;
		busy = true;
		try {
			const { name, description, manufacturer, model_number, notes, images } = listing;
			const photos = withImages
				? images.flatMap((path) => {
						const file = selected.has(path) ? files.get(path) : undefined;
						return file ? [file] : [];
					})
				: [];
			await onReview({
				name,
				description,
				manufacturer,
				model_number,
				notes,
				quantity: 1,
				importSource: 'amazon',
				originalFile: photos[0],
				additionalImages: photos.slice(1),
			});
		} catch {
			error = 'Could not open review. Try again.';
		} finally {
			busy = false;
		}
	}
</script>

<section
	class="mb-4 space-y-4 rounded-xl border border-neutral-700 p-4"
	aria-label="Import from Amazon"
>
	<h2 class="font-semibold">Import from Amazon</h2>
	{#if !listing}
		<form
			class="space-y-3"
			onsubmit={(event) => {
				event.preventDefault();
				void lookup();
			}}
		>
			<label class="block" for="amazon-url">Amazon product link</label>
			<input
				id="amazon-url"
				class="w-full rounded-lg border border-neutral-600 bg-neutral-900 p-3"
				inputmode="url"
				placeholder="amazon.it/dp/B0HCNR4BXS"
				bind:value={link}
				required
				maxlength="4096"
				disabled={busy}
			/>
			<Button type="submit" disabled={busy || !link.trim()}
				>{busy ? 'Looking up…' : 'Look up product'}</Button
			>
		</form>
	{:else}
		<p>{listing.name || 'Product name unavailable; enter it in review.'}</p>
		{#if listing.shortened}<p>Some product details were shortened to fit the item fields.</p>{/if}
		{#if listing.images.length}
			<p>Choose which product images to attach.</p>
			<Button
				variant="secondary"
				disabled={busy}
				onclick={() => listing?.images.forEach((path) => selected.add(path))}>Select all</Button
			>
			<div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
				{#each listing.images as path, index (path)}
					<label class="space-y-2 rounded-lg border border-neutral-700 p-2">
						<img
							class="aspect-square w-full object-contain"
							src={`https://m.media-amazon.com${path}`}
							alt={`Product image ${index + 1}`}
							loading="lazy"
							referrerpolicy="no-referrer"
						/>
						<input
							type="checkbox"
							checked={selected.has(path)}
							onchange={() => toggle(path)}
							disabled={busy}
						/>
						<span>Image {index + 1}</span>
						{#if failed.has(path)}<span class="block text-error-400">Download failed</span>{/if}
					</label>
				{/each}
			</div>
		{:else}
			<p>No product images are available.</p>
		{/if}
		<div class="flex flex-wrap gap-2">
			{#if selected.size}
				<Button onclick={downloadSelected} disabled={busy}>
					{busy
						? 'Preparing images…'
						: failed.size
							? 'Retry failed images'
							: 'Continue with selected images'}
				</Button>
			{/if}
			{#if failed.size && [...selected].some((path) => files.has(path))}
				<Button variant="secondary" onclick={() => openReview(true)} disabled={busy}
					>Continue with downloaded images</Button
				>
			{/if}
			<Button variant="secondary" onclick={() => openReview(false)} disabled={busy}
				>Continue without images</Button
			>
			<Button
				variant="secondary"
				disabled={busy}
				onclick={() => {
					listing = undefined;
					selected.clear();
					failed.clear();
					files.clear();
					error = '';
				}}>Try another link</Button
			>
		</div>
	{/if}
	{#if error}<p role="alert" class="text-error-400">{error}</p>{/if}
	<Button variant="secondary" onclick={onCancel}>Return to photo capture</Button>
</section>

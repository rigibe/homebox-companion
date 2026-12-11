import { expect, test } from './fixtures/test';
import { json } from './fixtures/api';
import { config, createdItem } from './fixtures/data';
import { selectLocation, uploadPhoto } from './helpers/scan';
import { fileURLToPath } from 'node:url';
import { readFileSync } from 'node:fs';

const photo = readFileSync(
	fileURLToPath(new URL('../../../tests/assets/multi_item_single_image.jpg', import.meta.url))
);
const notes = 'https://www.amazon.it/dp/B0HCNR4BXS';

test('a failed primary catalog attachment keeps the item and attempts the remaining photos', async ({
	page,
	api,
}) => {
	api.on('GET', '/api/config', () => json({ ...config('api_key'), amazon_import_enabled: true }));
	await page.route('https://m.media-amazon.com/**', (route) =>
		route.fulfill({ contentType: 'image/jpeg', body: photo })
	);
	await page.route('**/api/amazon/image?*', (route) =>
		route.fulfill({ contentType: 'image/jpeg', body: photo })
	);
	api.on('POST', '/api/amazon/lookup', () =>
		json({ name: 'Catalog item', notes, images: ['/images/I/one.jpg', '/images/I/two.jpg'] })
	);
	api.on('POST', '/api/items', () => json(createdItem('amazon')));
	let secondUploaded = false;
	api.on('POST', '/api/items/amazon/attachments', (request) => {
		if (request.postDataBuffer()?.includes('amazon-product-1.jpg'))
			return json({ detail: 'Rejected' }, 422);
		secondUploaded = true;
		return json({});
	});
	await selectLocation(page);
	await page.getByRole('button', { name: 'Amazon', exact: true }).click();
	await page.getByLabel('Amazon product link').fill(notes);
	await page.getByRole('button', { name: 'Look up product' }).click();
	await page.getByRole('button', { name: 'Select all' }).click();
	await page.getByRole('button', { name: 'Continue with selected images' }).click();
	await page.getByRole('button', { name: 'Confirm', exact: true }).click();
	await page.getByRole('button', { name: /Submit All Items/ }).click();
	await expect(page.getByText('Item created, but photo(s) 1 failed to upload.')).toBeVisible();
	expect(secondUploaded).toBe(true);
	expect(api.requests.filter((request) => request.method() === 'DELETE')).toHaveLength(0);
});

test('Amazon review recovers only the selected product photos and writes only on submission', async ({
	page,
	api,
}) => {
	api.allowPageError(/navigation aborted/);
	api.on('GET', '/api/config', () => json({ ...config('api_key'), amazon_import_enabled: true }));
	await page.route('https://m.media-amazon.com/**', (route) =>
		route.fulfill({ contentType: 'image/jpeg', body: photo })
	);
	const images = ['/images/I/one.jpg', '/images/I/two.jpg', '/images/I/three.jpg'];
	let lookups = 0;
	api.on('POST', '/api/amazon/lookup', () =>
		++lookups === 1
			? json({ detail: 'Lookup timed out. Try again.' }, 504)
			: json({
					name: 'Catalog item',
					description: '• Feature',
					manufacturer: 'Maker',
					model_number: 'M1',
					notes,
					images,
				})
	);
	let downloads = 0;
	await page.route('**/api/amazon/image?*', (route) => {
		const path = new URL(route.request().url()).searchParams.get('path');
		expect(path).not.toBe(images[0]);
		if (path === images[2] && ++downloads === 1) return route.fulfill({ status: 424 });
		return route.fulfill({ contentType: 'image/jpeg', body: photo });
	});
	const creations: unknown[] = [];
	api.on('POST', '/api/items', (request) => {
		creations.push(request.postDataJSON());
		return json(createdItem('amazon'));
	});
	const uploads: string[] = [];
	api.on('POST', '/api/items/amazon/attachments', (request) => {
		uploads.push(request.postDataBuffer()?.toString() ?? '');
		return json({});
	});
	await selectLocation(page);
	await uploadPhoto(page);
	await page.getByRole('button', { name: 'Import from Amazon' }).click();
	const input = page.getByLabel('Amazon product link');
	await input.fill('amazon.it/dp/B0HCNR4BXS');
	await page.getByRole('button', { name: 'Look up product' }).click();
	await expect(page.getByText('Lookup timed out. Try again.')).toBeVisible();
	await expect(input).toHaveValue('amazon.it/dp/B0HCNR4BXS');
	await page.getByRole('button', { name: 'Look up product' }).click();
	const imageCheckboxes = page.getByRole('checkbox', { name: /Image [1-3]/i });
	await expect(imageCheckboxes).toHaveCount(3);
	for (const checkbox of await imageCheckboxes.all()) {
		await expect(checkbox).not.toBeChecked();
	}
	await page.getByRole('checkbox', { name: /Image 2/i }).check();
	await page.getByRole('checkbox', { name: /Image 3/i }).check();
	await page.getByRole('button', { name: 'Continue with selected images' }).click();
	await expect(page.getByText('Download failed')).toBeVisible();
	await page.getByRole('button', { name: 'Retry failed images' }).click();
	await expect(page).toHaveURL(/\/review$/);
	await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Catalog item');
	await expect(page.getByLabel('Serial Number')).toHaveValue('');
	await expect(page.getByLabel('Purchase Price')).toHaveValue('');
	await expect(page.getByRole('button', { name: /AI Correction/i })).toHaveCount(0);
	await page.reload();
	await expect(page).toHaveURL(/\/location$/);
	await page.getByRole('button', { name: 'Resume Session' }).click();
	await expect(page).toHaveURL(/\/review$/);
	await expect(page.getByLabel('Notes')).toHaveValue(notes);
	await page.getByLabel('Name', { exact: true }).fill('Edited Amazon item');
	await page.getByRole('button', { name: 'Confirm', exact: true }).click();
	await expect(page).toHaveURL(/\/summary$/);
	expect(creations).toHaveLength(0);
	await page.getByRole('button', { name: /Submit All Items/ }).click();
	await expect(page).toHaveURL(/\/success$/);
	expect(creations).toEqual([
		expect.objectContaining({
			items: [expect.objectContaining({ name: 'Edited Amazon item', notes })],
		}),
	]);
	expect(uploads).toHaveLength(2);
	expect(uploads[0]).toContain('amazon-product-2.jpg');
	expect(uploads[1]).toContain('amazon-product-3.jpg');
});

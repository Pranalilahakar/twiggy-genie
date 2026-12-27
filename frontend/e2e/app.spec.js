import { test, expect } from '@playwright/test'
import { createHash } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

test('complete synthetic browser cart and checkout journey', async ({ page }) => {
  await page.goto('/')

  await page.getByLabel('Your city').fill('Pune')
  await page.getByLabel('Food preference').selectOption('veg')
  await page.getByLabel('Your food budget (₹)').fill('500')
  await page.getByRole('button', { name: /Create my profile/i }).click()

  await expect(page.getByText("What's on your")).toBeVisible()

  const token = await page.evaluate(() =>
    sessionStorage.getItem('twiggy_token'),
  )
  expect(token).toBeTruthy()
  writeFileSync(
    join(tmpdir(), 'twiggy-browser-test-token-hash.txt'),
    createHash('sha256').update(token).digest('hex'),
  )

  await page.getByRole('button', { name: /Explore restaurant/i }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible()

  await page
    .getByRole('button', { name: '+ Add' })
    .first()
    .click()
  await expect(page.getByText(/added to your cart/i)).toBeVisible()

  await page
    .getByRole('button', { name: /Increase .* quantity/i })
    .click()
  await expect(page.getByText(/Updated .* quantity/i)).toBeVisible()

  await page
    .getByRole('button', { name: /Decrease .* quantity/i })
    .click()

  await page
    .getByRole('button', { name: 'Create order preview' })
    .click()
  await expect(page.getByText('Final payable amount')).toBeVisible()

  await page
    .getByRole('checkbox', {
      name: 'I explicitly confirm this preview.',
    })
    .check()

  await page
    .getByRole('button', { name: 'Place confirmed order' })
    .click()

  await expect(page.getByText('Order placed successfully')).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.getByText(/is now PLACED/i)).toBeVisible()
})

test('mobile layout renders profile and cart-safe states', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')

  await expect(page.getByText("Good food.")).toBeVisible()
  await expect(
    page.getByRole('button', { name: /Create my profile/i }),
  ).toBeVisible()
})

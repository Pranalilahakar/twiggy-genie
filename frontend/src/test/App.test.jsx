import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from '../App'

const api = vi.hoisted(() => ({
  createProfile: vi.fn(),
  getProfile: vi.fn(),
  updateProfile: vi.fn(),
  searchRestaurants: vi.fn(),
  getMenu: vi.fn(),
  getCart: vi.fn(),
  addCartItem: vi.fn(),
  updateCartItem: vi.fn(),
  removeCartItem: vi.fn(),
  clearCart: vi.fn(),
  createOrderPreview: vi.fn(),
  placeOrder: vi.fn(),
  sendGenieMessage: vi.fn(),
  getOrders: vi.fn(),
  trackOrder: vi.fn(),
  cancelOrder: vi.fn(),
}))

vi.mock('../lib/api', () => api)

const dish = {
  id: 'D0001',
  name: 'Jeera Rice',
  veg_type: 'veg',
  jain_friendly: true,
  price: '286.00',
  prep_minutes: 15,
  rating: 4.7,
  allergens: [],
}

const cartItem = {
  id: 'cart-item-1',
  dish_id: dish.id,
  dish_name: dish.name,
  restaurant_name: 'Masala Kitchen 17',
  quantity: 1,
  unit_price: '286.00',
  line_total: '286.00',
}

let cart

beforeEach(() => {
  sessionStorage.setItem('twiggy_token', 'test-token')
  cart = {
    cart_id: 'cart-1',
    items: [cartItem],
    subtotal: '286.00',
    budget: '500.00',
    budget_exceeded: false,
  }

  api.getProfile.mockResolvedValue({
    user_id: 'user-1',
    diet: 'veg',
    allergens: [],
    city: 'Pune',
    budget: 500,
  })
  api.searchRestaurants.mockResolvedValue([
    {
      id: 'R017',
      name: 'Masala Kitchen 17',
      cuisine: 'North Indian',
      city: 'Pune',
      rating: 4.7,
      open_hours: '10:00-23:00',
      is_open: true,
      price_band: 2,
    },
  ])
  api.getOrders.mockResolvedValue([])
  api.getCart.mockImplementation(async () => ({
    ...cart,
    items: cart.items.map((item) => ({ ...item })),
  }))
  api.getMenu.mockResolvedValue([dish])
  api.addCartItem.mockImplementation(async (_token, dishId, quantity = 1) => {
    if (!cart.items.some((item) => item.dish_id === dishId)) {
      cart.items = [{ ...cartItem, quantity }]
      cart.subtotal = (Number(cartItem.unit_price) * quantity).toFixed(2)
      cart.budget_exceeded = Number(cart.subtotal) > Number(cart.budget)
    }
    return cart
  })
  api.updateCartItem.mockImplementation(async (_token, dishId, quantity) => {
    cart.items = cart.items.map((item) =>
      item.dish_id === dishId
        ? {
            ...item,
            quantity,
            line_total: (Number(item.unit_price) * quantity).toFixed(2),
          }
        : item,
    )
    cart.subtotal = cart.items
      .reduce((sum, item) => sum + Number(item.line_total), 0)
      .toFixed(2)
    cart.budget_exceeded = Number(cart.subtotal) > Number(cart.budget)
    return cart
  })
  api.removeCartItem.mockImplementation(async (_token, dishId) => {
    cart.items = cart.items.filter((item) => item.dish_id !== dishId)
    cart.subtotal = '0.00'
    cart.budget_exceeded = false
    return cart
  })
  api.clearCart.mockImplementation(async () => {
    cart.items = []
    cart.subtotal = '0.00'
    cart.budget_exceeded = false
    return cart
  })
  api.createOrderPreview.mockResolvedValue({
    preview_id: 'preview-123',
    status: 'pending',
    created_at: '2026-12-25T17:00:00Z',
    expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
    restaurants: [],
    items: [cartItem],
    subtotal: '286.00',
    delivery_fee: '0.00',
    grand_total: '286.00',
    user_budget: '500.00',
    budget_exceeded: false,
    requires_explicit_confirmation: true,
    high_value_confirmation_required: false,
    confirmation_message: 'Please confirm',
  })
  api.placeOrder.mockResolvedValue({
    order_id: 'order-123',
    status: 'PLACED',
    grand_total: '286.00',
  })
  api.sendGenieMessage.mockResolvedValue({
    session_id: 'session-1',
    status: 'ok',
    reply: 'Preview ready.',
    tool_calls: [],
  })
})

afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.clearAllMocks()
  vi.restoreAllMocks()
})

async function openMenu() {
  render(<App />)
  await screen.findByText('Masala Kitchen 17')
  fireEvent.click(screen.getByRole('button', { name: /explore restaurant/i }))
  await screen.findAllByText(dish.name)
}

describe('frontend cart and checkout', () => {
  it('increases and decreases quantity and refreshes totals', async () => {
    await openMenu()

    const increase = screen.getByRole('button', {
      name: `Increase ${dish.name} quantity`,
    })
    fireEvent.click(increase)

    await waitFor(() =>
      expect(api.updateCartItem).toHaveBeenCalledWith(
        'test-token',
        dish.id,
        2,
      ),
    )

    await screen.findByText('Updated Jeera Rice quantity.')
    expect(screen.getAllByText('₹572.00').length).toBeGreaterThan(0)

    fireEvent.click(
      screen.getByRole('button', {
        name: `Decrease ${dish.name} quantity`,
      }),
    )
    await waitFor(() =>
      expect(api.updateCartItem).toHaveBeenCalledWith(
        'test-token',
        dish.id,
        1,
      ),
    )
  })

  it('removes an item and supports clearing the cart', async () => {
    await openMenu()
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await screen.findByText('Jeera Rice removed from your cart.')
    expect(screen.getByText('₹0.00')).toBeInTheDocument()

    // Re-add, then verify the clear-cart confirmation action.
    fireEvent.click(screen.getByRole('button', { name: '+ Add' }))
    await screen.findByText('Jeera Rice added to your cart!')
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: 'Clear cart' }))
    await screen.findByText('Your cart was cleared.')
  })

  it('creates a preview and requires explicit confirmation', async () => {
    await openMenu()
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )

    await screen.findByText('Final payable amount')
    expect(api.createOrderPreview).toHaveBeenCalledWith('test-token')

    const place = screen.getByRole('button', {
      name: 'Place confirmed order',
    })
    expect(place).toBeDisabled()

    fireEvent.click(
      screen.getByRole('checkbox', {
        name: 'I explicitly confirm this preview.',
      }),
    )
    expect(place).not.toBeDisabled()

    fireEvent.click(place)
    await screen.findByText('Order placed successfully')
    expect(api.placeOrder).toHaveBeenCalledWith(
      'test-token',
      'preview-123',
      false,
    )
  })

  it('requires additional confirmation for a high-value preview', async () => {
    api.createOrderPreview.mockResolvedValue({
      preview_id: 'preview-high',
      status: 'pending',
      expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
      items: [{ ...cartItem, line_total: '2500.00' }],
      subtotal: '2500.00',
      delivery_fee: '0.00',
      grand_total: '2500.00',
      user_budget: '5000.00',
      budget_exceeded: false,
      high_value_confirmation_required: true,
      confirmation_message: 'Additional confirmation required',
    })

    await openMenu()
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )
    await screen.findByText(/additionally confirm this order above/i)

    fireEvent.click(
      screen.getByRole('checkbox', {
        name: 'I explicitly confirm this preview.',
      }),
    )
    const place = screen.getByRole('button', {
      name: 'Place confirmed order',
    })
    expect(place).toBeDisabled()

    fireEvent.click(
      screen.getByRole('checkbox', {
        name: 'I additionally confirm this order above ₹2,000.',
      }),
    )
    expect(place).not.toBeDisabled()

    fireEvent.click(place)
    await screen.findByText('Order placed successfully')
    expect(api.placeOrder).toHaveBeenCalledWith(
      'test-token',
      'preview-high',
      true,
    )
  })

  it('blocks empty-cart checkout and handles checkout API errors', async () => {
    cart.items = []
    cart.subtotal = '0.00'
    await openMenu()

    expect(
      screen.getByText(/add a dish before creating a preview/i),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Create order preview' }),
    ).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: '+ Add' }))
    await screen.findByText('Jeera Rice added to your cart!')

    api.createOrderPreview.mockRejectedValueOnce(
      Object.assign(new Error('Cart is empty'), { status: 400 }),
    )
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )
    await screen.findByText('Cart is empty')
  })

  it('invalidates the preview after a cart quantity change', async () => {
    await openMenu()
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )
    await screen.findByText('Final payable amount')

    fireEvent.click(
      screen.getByRole('button', {
        name: `Increase ${dish.name} quantity`,
      }),
    )
    await waitFor(() =>
      expect(api.updateCartItem).toHaveBeenCalledWith(
        'test-token',
        dish.id,
        2,
      ),
    )
    await waitFor(() =>
      expect(
        screen.queryByText('Final payable amount'),
      ).not.toBeInTheDocument(),
    )
  })

  it('blocks an expired preview and duplicate placement clicks', async () => {
    api.createOrderPreview.mockResolvedValueOnce({
      preview_id: 'preview-expired',
      status: 'pending',
      expires_at: new Date(Date.now() - 1000).toISOString(),
      items: [cartItem],
      subtotal: '286.00',
      delivery_fee: '0.00',
      grand_total: '286.00',
      user_budget: '500.00',
      budget_exceeded: false,
      high_value_confirmation_required: false,
    })

    await openMenu()
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )
    await screen.findByText(/this preview has expired/i)
    expect(
      screen.getByRole('button', { name: 'Place confirmed order' }),
    ).toBeDisabled()

    api.createOrderPreview.mockResolvedValueOnce({
      preview_id: 'preview-valid',
      status: 'pending',
      expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
      items: [cartItem],
      subtotal: '286.00',
      delivery_fee: '0.00',
      grand_total: '286.00',
      user_budget: '500.00',
      budget_exceeded: false,
      high_value_confirmation_required: false,
    })
    fireEvent.click(
      screen.getByRole('button', { name: 'Create order preview' }),
    )
    await screen.findByText('Final payable amount')
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: 'I explicitly confirm this preview.',
      }),
    )
    const place = screen.getByRole('button', {
      name: 'Place confirmed order',
    })
    fireEvent.click(place)
    fireEvent.click(place)
    await screen.findByText('Order placed successfully')
    expect(api.placeOrder).toHaveBeenCalledTimes(1)
  })
})


describe('delivery city selector', () => {
  it('opens the city selector and displays supported cities', async () => {
    render(<App />)

    await screen.findByText('Masala Kitchen 17')

    fireEvent.click(
      screen.getByRole('button', { name: /change delivery city/i }),
    )

    expect(
      await screen.findByRole('dialog', {
        name: 'Choose your delivery city',
      }),
    ).toBeInTheDocument()

    expect(screen.getByRole('button', { name: /Mumbai/ })).toBeInTheDocument()
    expect(
      screen.getByRole('dialog', {
        name: 'Choose your delivery city',
      }),
    ).toHaveTextContent('Pune')
    expect(screen.getByRole('button', { name: /Bengaluru/ })).toBeInTheDocument()
  })

  it('saves the selected city and refreshes restaurants', async () => {
    api.updateProfile.mockResolvedValue({
      user_id: 'user-1',
      diet: 'veg',
      allergens: [],
      city: 'Mumbai',
      budget: 500,
    })

    render(<App />)
    await screen.findByText('Masala Kitchen 17')

    fireEvent.click(
      screen.getByRole('button', { name: /change delivery city/i }),
    )

    fireEvent.click(
      await screen.findByRole('button', { name: /Mumbai/ }),
    )

    await waitFor(() => {
      expect(api.updateProfile).toHaveBeenCalledWith(
        'test-token',
        { city: 'Mumbai' },
      )
    })

    expect(
      await screen.findByRole('button', {
        name: /change delivery city\. current city: Mumbai/i,
      }),
    ).toBeInTheDocument()

    expect(api.searchRestaurants).toHaveBeenCalled()
    await waitFor(() => {
      expect(api.searchRestaurants).toHaveBeenCalled()
    })
  })
})



describe('onboarding city selection', () => {
  beforeEach(() => {
    sessionStorage.removeItem('twiggy_token')

    api.createProfile.mockResolvedValue({
      token: 'new-user-token',
    })

    api.getProfile.mockResolvedValue({
      user_id: 'new-user-1',
      diet: 'veg',
      allergens: [],
      city: 'Mumbai',
      budget: 500,
    })
  })

  it('shows the six supported cities with Pune selected by default', () => {
    render(<App />)

    const citySelect = screen.getByRole('combobox', {
      name: /your city/i,
    })

    expect(citySelect).toHaveValue('Pune')

    for (const city of [
      'Bengaluru',
      'Chennai',
      'Delhi',
      'Hyderabad',
      'Mumbai',
      'Pune',
    ]) {
      expect(
        screen.getByRole('option', { name: city }),
      ).toBeInTheDocument()
    }
  })

  it('submits the selected city when creating a profile', async () => {
    render(<App />)

    fireEvent.change(
      screen.getByRole('combobox', { name: /your city/i }),
      { target: { value: 'Mumbai' } },
    )

    fireEvent.click(
      screen.getByRole('button', { name: /create my profile/i }),
    )

    await waitFor(() => {
      expect(api.createProfile).toHaveBeenCalledWith({
        diet: 'veg',
        allergens: [],
        city: 'Mumbai',
        budget: 500,
      })
    })

    await waitFor(() => {
      expect(api.getProfile).toHaveBeenCalledWith('new-user-token')
    })
  })
})

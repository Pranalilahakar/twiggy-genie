
import { useEffect, useRef, useState } from 'react'
import {
  Utensils,
  MapPin,
  Search,
  ShoppingBag,
  Sparkles,
  Leaf,
  Star,
  Clock,
  LogOut,
  LoaderCircle,
  ChefHat,
} from 'lucide-react'

import {
  createProfile,
  getProfile,
  searchRestaurants,
  getMenu,
  getCart,
  addCartItem,
  updateCartItem,
  removeCartItem,
  clearCart,
  createOrderPreview,
  placeOrder,
  sendGenieMessage,
  getOrders,
  trackOrder,
  cancelOrder,
  updateProfile,
} from './lib/api'

import './App.css'

const initialForm = {
  diet: 'veg',
  allergens: [],
  city: 'Pune',
  budget: '500',
}

const allergenOptions = [
  'milk',
  'peanuts',
  'nuts',
  'gluten',
  'soy',
  'eggs',
  'shellfish',
]

function App() {
  const [token, setToken] = useState(
    () => sessionStorage.getItem('twiggy_token') || '',
  )

  const [profile, setProfile] = useState(null)
  const [cityModalOpen, setCityModalOpen] = useState(false)
  const [citySearch, setCitySearch] = useState('')
  const [citySaving, setCitySaving] = useState(false)
  const [cityError, setCityError] = useState('')
  const [form, setForm] = useState(initialForm)

  const [restaurants, setRestaurants] = useState([])
  const [search, setSearch] = useState('')

  const [loading, setLoading] = useState(
    () => Boolean(sessionStorage.getItem('twiggy_token')),
  )
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [sessionRestoreError, setSessionRestoreError] = useState('')

  // Order lifecycle state
  const [orders, setOrders] = useState([])
  const [ordersLoading, setOrdersLoading] = useState(false)
  const [ordersError, setOrdersError] = useState('')
  const [orderTracking, setOrderTracking] = useState(null)

  // Restaurant menu state
  const [selectedRestaurant, setSelectedRestaurant] = useState(null)
  const [menuDishes, setMenuDishes] = useState([])
  const [menuLoading, setMenuLoading] = useState(false)
  const [menuError, setMenuError] = useState('')

  // Cart state
  const [cart, setCart] = useState(null)
  const [cartLoading, setCartLoading] = useState(false)
  const [cartMessage, setCartMessage] = useState('')
  const [cartMutationLoading, setCartMutationLoading] = useState('')

  // Checkout preview state
  const [checkoutPreview, setCheckoutPreview] = useState(null)
  const [checkoutLoading, setCheckoutLoading] = useState(false)
  const [checkoutError, setCheckoutError] = useState('')
  const [checkoutConfirmed, setCheckoutConfirmed] = useState(false)
  const [checkoutHighConfirmed, setCheckoutHighConfirmed] = useState(false)
  const [placingOrder, setPlacingOrder] = useState(false)
  const [placedOrder, setPlacedOrder] = useState(null)
  const [chatPreviewNotice, setChatPreviewNotice] = useState('')
  const [checkoutClock, setCheckoutClock] = useState(0)

  // Genie chat state
  const [chatInput, setChatInput] = useState('')
  const [chatLoading, setChatLoading] = useState(false)
  const [chatSessionId, setChatSessionId] = useState(null)
  const [chatMessages, setChatMessages] = useState([
    {
      role: 'assistant',
      text: 'Hi! I am Genie. Tell me what you feel like eating today. I can find restaurants, recommend dishes, and help you manage your cart.',
      tools: [],
    },
  ])
  const chatEndRef = useRef(null)
  const menuRequestId = useRef(0)

  // Load restaurants
  async function loadRestaurants(activeToken, filters = {}) {
    setLoading(true)
    setError('')

    try {
      const data = await searchRestaurants(activeToken, filters)
      setRestaurants(Array.isArray(data) ? data : data.items || [])
    } catch (err) {
      setError(err.message || 'Could not load restaurants.')
    } finally {
      setLoading(false)
    }
  }

  const supportedCities = [
    'Bengaluru',
    'Chennai',
    'Delhi',
    'Hyderabad',
    'Mumbai',
    'Pune',
  ]

  const filteredCities = supportedCities.filter((city) =>
    city.toLowerCase().includes(citySearch.trim().toLowerCase()),
  )

  async function handleCityChange(city) {
    if (!token || citySaving) return

    if (city === profile?.city) {
      setCityModalOpen(false)
      return
    }

    setCitySaving(true)
    setCityError('')
    setError('')
    setSuccess('')

    try {
      const updatedProfile = await updateProfile(token, { city })

      setProfile(updatedProfile)
      setSearch('')
      setSelectedRestaurant(null)
      setMenuDishes([])
      setMenuError('')
      setCityModalOpen(false)
      setCitySearch('')
      setSuccess(`Delivery city changed to ${updatedProfile.city}.`)

      await loadRestaurants(token)
    } catch (err) {
      setCityError(err.message || 'Could not update your delivery city.')
    } finally {
      setCitySaving(false)
    }
  }

  async function loadOrders(activeToken) {
    setOrdersLoading(true)
    setOrdersError('')

    try {
      const data = await getOrders(activeToken)
      setOrders(Array.isArray(data) ? data : [])
    } catch (err) {
      setOrdersError(err.message || 'Could not load your orders.')
    } finally {
      setOrdersLoading(false)
    }
  }

  async function restoreSession(activeToken = token) {
    try {
      const user = await getProfile(activeToken)
      setProfile(user)
      await Promise.all([
        loadRestaurants(activeToken),
        loadOrders(activeToken),
      ])
    } catch (err) {
      if (err.status === 401) {
        sessionStorage.removeItem('twiggy_token')
        setToken('')
        setProfile(null)
        setError('Your session expired. Please create a new profile.')
      } else {
        setSessionRestoreError(
          err.message || 'Could not restore your session. Please try again.',
        )
      }
    } finally {
      setLoading(false)
    }
  }

  // Restore existing session
  useEffect(() => {
    if (!token) return
    let active = true

    getProfile(token)
      .then(async (user) => {
        if (!active) return
        setProfile(user)
        await Promise.all([
          loadRestaurants(token),
          loadOrders(token),
        ])
      })
      .catch((err) => {
        if (!active) return
        if (err.status === 401) {
          sessionStorage.removeItem('twiggy_token')
          setToken('')
          setProfile(null)
          setError('Your session expired. Please create a new profile.')
        } else {
          setSessionRestoreError(
            err.message || 'Could not restore your session. Please try again.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [chatMessages, chatLoading])

  useEffect(() => {
    if (!checkoutPreview) return

    const intervalId = window.setInterval(() => {
      setCheckoutClock(Date.now())
    }, 1000)

    return () => window.clearInterval(intervalId)
  }, [checkoutPreview])

  const checkoutPreviewExpired = Boolean(
    checkoutPreview &&
      new Date(checkoutPreview.expires_at).getTime() <= checkoutClock,
  )

  // Update profile form
  function updateField(event) {
    const { name, value } = event.target

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }))
  }

  // Select or unselect allergens
  function toggleAllergen(allergen) {
    setForm((previous) => ({
      ...previous,
      allergens: previous.allergens.includes(allergen)
        ? previous.allergens.filter((item) => item !== allergen)
        : [...previous.allergens, allergen],
    }))
  }

  // Create profile
  async function handleCreateProfile(event) {
    event.preventDefault()

    setLoading(true)
    setError('')
    setSuccess('')

    try {
      const result = await createProfile({
        diet: form.diet,
        allergens: form.allergens,
        city: form.city.trim(),
        budget: Number(form.budget),
      })

      sessionStorage.setItem('twiggy_token', result.token)
      setToken(result.token)

      const user = await getProfile(result.token)

      setProfile(user)
      setSuccess('Your profile is ready. Welcome to Twiggy Genie!')

      await Promise.all([
        loadRestaurants(result.token),
        loadOrders(result.token),
      ])
    } catch (err) {
      setError(err.message || 'Profile creation failed.')
    } finally {
      setLoading(false)
    }
  }

  // Search restaurants
  async function handleSearch(event) {
    event.preventDefault()

    await loadRestaurants(
      token,
      search.trim() ? { cuisine: search.trim() } : {},
    )
  }

  // Send message to Gemini Genie
  async function handleSendMessage(event) {
    event.preventDefault()

    const message = chatInput.trim()

    if (!message || chatLoading) return

    setChatInput('')
    setChatLoading(true)

    setChatMessages((previous) => [
      ...previous,
      {
        role: 'user',
        text: message,
        tools: [],
      },
    ])

    try {
      const response = await sendGenieMessage(
        token,
        message,
        chatSessionId,
      )

      if (response.session_id) {
        setChatSessionId(response.session_id)
      }
      const toolCalls = response.tool_calls || []
      const placedAnOrder = toolCalls.some(
        (tool) => tool.name === 'place_order' && tool.result?.ok === true,
      )
      const changedCart = toolCalls.some(
        (tool) =>
          ['add_to_cart', 'remove_from_cart'].includes(tool.name) &&
          tool.result?.ok === true,
      )
      const chatPreview = toolCalls.find(
        (tool) => tool.name === 'preview_order' && tool.result?.ok === true,
      )

      setChatMessages((previous) => [
        ...previous,
        {
          role: 'assistant',
          text: response.reply || 'I could not generate a response.',
          tools: response.tool_calls || [],
          status: response.status,
        },
      ])

      if (placedAnOrder) {
        await loadOrders(token)
      }
      if (changedCart) {
        setCheckoutPreview(null)
        setCheckoutConfirmed(false)
        setCheckoutHighConfirmed(false)
        setPlacedOrder(null)
        try {
          setCart(await getCart(token))
        } catch (err) {
          setError(err.message || 'Could not refresh your cart.')
        }
      }
      if (chatPreview?.result?.preview) {
        setChatPreviewNotice(
          'Genie generated a preview. Review it below and explicitly confirm through Checkout before placement.',
        )
      }
    } catch (err) {
      setChatInput(message)
      setChatMessages((previous) => [
        ...previous,
        {
          role: 'assistant',
          text: err.message || 'Genie is temporarily unavailable. Please try again.',
          tools: [],
          status: 'error',
        },
      ])
    } finally {
      setChatLoading(false)
    }
  }

  // Open restaurant and load its menu
  async function openRestaurant(restaurant) {
    const requestId = ++menuRequestId.current
    setSelectedRestaurant(restaurant)
    setMenuDishes([])
    setMenuError('')
    setCartMessage('')
    setMenuLoading(true)

    try {
      const data = await getMenu(token, restaurant.id)
      if (requestId !== menuRequestId.current) return

      const dishes = Array.isArray(data)
        ? data
        : data.items || data.dishes || []

      setMenuDishes(dishes)

      const cartData = await getCart(token)
      if (requestId !== menuRequestId.current) return
      setCart(cartData)
    } catch (err) {
      if (requestId === menuRequestId.current) {
        setMenuError(err.message || 'Could not load this restaurant menu.')
      }
    } finally {
      if (requestId === menuRequestId.current) setMenuLoading(false)
    }
  }

  // Add a dish to cart
  async function handleAddToCart(dish) {
    setCartLoading(true)
    setCartMessage('')
    setMenuError('')

    try {
      await addCartItem(token, dish.id, 1)

      const updatedCart = await getCart(token)

      setCart(updatedCart)
      setCheckoutPreview(null)
      setCheckoutConfirmed(false)
      setCheckoutHighConfirmed(false)
      setPlacedOrder(null)
      setChatPreviewNotice('')
      setCartMessage(dish.name + ' added to your cart!')
    } catch (err) {
      setMenuError(err.message || 'Could not add this dish to your cart.')
    } finally {
      setCartLoading(false)
    }
  }

  function invalidateCheckout() {
    setCheckoutPreview(null)
    setCheckoutConfirmed(false)
    setCheckoutHighConfirmed(false)
    setPlacedOrder(null)
  }

  async function refreshCartAfterMutation() {
    try {
      const updatedCart = await getCart(token)
      setCart(updatedCart)
      invalidateCheckout()
      setChatPreviewNotice('')
    } catch (err) {
      setCartMessage('')
      setMenuError(err.message || 'Could not refresh your cart.')
    }
  }

  async function handleUpdateCartQuantity(item, quantity) {
    const nextQuantity = Math.max(1, Number(quantity))
    if (!Number.isInteger(nextQuantity) || nextQuantity < 1) return

    setCartMutationLoading(item.dish_id)
    setMenuError('')
    setCartMessage('')

    try {
      await updateCartItem(token, item.dish_id, nextQuantity)
      await refreshCartAfterMutation()
      setCartMessage(`Updated ${item.dish_name} quantity.`)
    } catch (err) {
      setMenuError(err.message || 'Could not update this cart item.')
    } finally {
      setCartMutationLoading('')
    }
  }

  async function handleRemoveCartItem(item) {
    setCartMutationLoading(item.dish_id)
    setMenuError('')
    setCartMessage('')

    try {
      await removeCartItem(token, item.dish_id)
      await refreshCartAfterMutation()
      setCartMessage(`${item.dish_name} removed from your cart.`)
    } catch (err) {
      setMenuError(err.message || 'Could not remove this cart item.')
    } finally {
      setCartMutationLoading('')
    }
  }

  async function handleClearCart() {
    if (!window.confirm('Clear every item from your cart?')) return

    setCartMutationLoading('clear')
    setMenuError('')
    setCartMessage('')

    try {
      await clearCart(token)
      await refreshCartAfterMutation()
      setCartMessage('Your cart was cleared.')
    } catch (err) {
      setMenuError(err.message || 'Could not clear your cart.')
    } finally {
      setCartMutationLoading('')
    }
  }

  async function handleCreatePreview() {
    if (!cart?.items?.length || checkoutLoading) return

    setCheckoutLoading(true)
    setCheckoutError('')
    setPlacedOrder(null)
    setCheckoutConfirmed(false)
    setCheckoutHighConfirmed(false)

    try {
      const preview = await createOrderPreview(token)
      setCheckoutPreview(preview)
      setCheckoutClock(Date.now())
      setChatPreviewNotice('')
    } catch (err) {
      setCheckoutPreview(null)
      setCheckoutError(err.message || 'Could not create an order preview.')
    } finally {
      setCheckoutLoading(false)
    }
  }

  async function handlePlaceOrder() {
    if (
      !checkoutPreview ||
      !checkoutConfirmed ||
      placingOrder ||
      checkoutPreviewExpired
    ) {
      return
    }

    if (
      checkoutPreview.high_value_confirmation_required &&
      !checkoutHighConfirmed
    ) {
      return
    }

    setPlacingOrder(true)
    setCheckoutError('')

    try {
      const order = await placeOrder(
        token,
        checkoutPreview.preview_id,
        checkoutHighConfirmed,
      )
      setPlacedOrder(order)
      setCheckoutPreview(null)
      setCheckoutConfirmed(false)
      setCheckoutHighConfirmed(false)
      setCart(await getCart(token))
      await loadOrders(token)
      setCartMessage('Order placed successfully.')
    } catch (err) {
      setCheckoutError(err.message || 'Could not place the order.')
      if (
        err.status === 409 ||
        /cart has changed|preview|expired|already been used/i.test(err.message)
      ) {
        setCheckoutPreview(null)
        setCheckoutConfirmed(false)
        setCheckoutHighConfirmed(false)
      }
    } finally {
      setPlacingOrder(false)
    }
  }

  // Close menu
  function closeRestaurantMenu() {
    menuRequestId.current += 1
    setSelectedRestaurant(null)
    setMenuDishes([])
    setMenuError('')
    setCartMessage('')
  }

  async function toggleOrderTracking(orderId) {
    if (orderTracking?.orderId === orderId) {
      setOrderTracking(null)
      return
    }

    setOrderTracking({ orderId, loading: true, data: null, error: '' })
    try {
      const data = await trackOrder(token, orderId)
      setOrderTracking({ orderId, loading: false, data, error: '' })
    } catch (err) {
      setOrderTracking({
        orderId,
        loading: false,
        data: null,
        error: err.message || 'Could not load order status history.',
      })
    }
  }

  async function handleCancelOrder(order) {
    const confirmed = window.confirm(
      'Cancel this order? This action cannot be undone.',
    )
    if (!confirmed) return

    setOrdersError('')
    try {
      await cancelOrder(token, order.order_id)
      await loadOrders(token)
      if (orderTracking?.orderId === order.order_id) {
        setOrderTracking({
          orderId: order.order_id,
          loading: true,
          data: null,
          error: '',
        })
        try {
          const data = await trackOrder(token, order.order_id)
          setOrderTracking({
            orderId: order.order_id,
            loading: false,
            data,
            error: '',
          })
        } catch (err) {
          setOrderTracking({
            orderId: order.order_id,
            loading: false,
            data: null,
            error: err.message || 'Could not refresh order status history.',
          })
        }
      }
    } catch (err) {
      setOrdersError(err.message || 'Could not cancel this order.')
    }
  }

  // Logout
  function handleLogout() {
    menuRequestId.current += 1
    sessionStorage.removeItem('twiggy_token')

    setToken('')
    setProfile(null)
    setRestaurants([])
    setSearch('')
    setSuccess('')
    setError('')
    setSessionRestoreError('')
    setOrders([])
    setOrdersError('')
    setOrderTracking(null)

    setSelectedRestaurant(null)
    setMenuDishes([])
    setCart(null)
    setCartMutationLoading('')
    setCheckoutPreview(null)
    setCheckoutLoading(false)
    setCheckoutError('')
    setCheckoutConfirmed(false)
    setCheckoutHighConfirmed(false)
    setPlacingOrder(false)
    setPlacedOrder(null)
    setChatPreviewNotice('')

    setChatInput('')
    setChatSessionId(null)
    setChatMessages([
      {
        role: 'assistant',
        text: 'Hi! I am Genie. Tell me what you feel like eating today.',
        tools: [],
      },
    ])
  }

  return (
    <div className="app-shell">

      {/* NAVIGATION */}
      <header className="topbar">
        <a className="brand" href="#home">
          <span className="brand-icon">
            <Utensils size={21} />
          </span>

          <span>
            Twiggy<span className="brand-highlight">Genie</span>
          </span>
        </a>

        <div className="topbar-right">
          {token && profile ? (
            <button
              className="delivery-location city-location-button"
              type="button"
              onClick={() => {
                setCityError('')
                setCitySearch('')
                setCityModalOpen(true)
              }}
              aria-label={`Change delivery city. Current city: ${profile.city}`}
            >
              <MapPin size={16} />
              {profile.city}
              <span aria-hidden="true">?</span>
            </button>
          ) : (
            <span className="delivery-location">
              <MapPin size={16} />
              Choose your city
            </span>
          )}

          {token && (
            <button
              className="logout-button"
              onClick={handleLogout}
              type="button"
            >
              <LogOut size={16} />
              Sign out
            </button>
          )}
        </div>
      </header>

      {/* PROFILE SETUP */}
      {token && !profile ? (
        <main className="session-restore" aria-live="polite">
          {loading ? (
            <div className="loading-state">
              <LoaderCircle className="spin" size={28} />
              <p>Restoring your session...</p>
            </div>
          ) : (
            <div className="empty-state">
              <h2>Your session could not be restored</h2>
              <p>
                {sessionRestoreError ||
                  'Please retry, or sign out and create a new profile.'}
              </p>
              <button
                className="primary-button"
                type="button"
                onClick={() => {
                  setSessionRestoreError('')
                  setLoading(true)
                  restoreSession(token)
                }}
              >
                Retry
              </button>
            </div>
          )}
        </main>
      ) : !token ? (
        <main className="onboarding-layout" id="home">

          <section className="welcome-panel">
            <div className="eyebrow">
              <Sparkles size={15} />
              YOUR PERSONAL FOOD ASSISTANT
            </div>

            <h1>
              Good food.
              <br />
              Great choices.
              <br />
              <span>One Genie.</span>
            </h1>

            <p>
              Tell us what you love to eat. Genie will help you discover
              restaurants and dishes that match your preferences.
            </p>

            <div className="welcome-points">
              <div>
                <Leaf size={18} />
                Diet-aware recommendations
              </div>

              <div>
                <ChefHat size={18} />
                Restaurant discovery
              </div>

              <div>
                <ShoppingBag size={18} />
                Clear order previews
              </div>
            </div>

            <div className="welcome-decoration">🍜</div>
          </section>

          <section className="profile-card">
            <div className="card-heading">
              <span className="card-icon">
                <Utensils size={20} />
              </span>

              <div>
                <h2>Let's set your table</h2>
                <p>Create your food preferences to get started.</p>
              </div>
            </div>

            <form onSubmit={handleCreateProfile}>

              <label htmlFor="city">Your city</label>

              <select
                id="city"
                name="city"
                value={form.city}
                onChange={updateField}
                required
              >
                {supportedCities.map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>

              <label htmlFor="diet">Food preference</label>

              <select
                id="diet"
                name="diet"
                value={form.diet}
                onChange={updateField}
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-vegetarian</option>
              </select>

              <label>Allergens to avoid</label>

              <div className="allergen-list">
                {allergenOptions.map((item) => (
                  <button
                    key={item}
                    type="button"
                    className={
                      form.allergens.includes(item)
                        ? 'allergen-chip selected'
                        : 'allergen-chip'
                    }
                    onClick={() => toggleAllergen(item)}
                    aria-pressed={form.allergens.includes(item)}
                  >
                    {form.allergens.includes(item) ? '✓ ' : '+ '}
                    {item}
                  </button>
                ))}
              </div>

              <label htmlFor="budget">Your food budget (₹)</label>

              <input
                id="budget"
                name="budget"
                type="number"
                min="1"
                step="1"
                value={form.budget}
                onChange={updateField}
                required
              />

              {error && (
                <p className="message error-message">{error}</p>
              )}

              {success && (
                <p className="message success-message">{success}</p>
              )}

              <button
                className="primary-button"
                type="submit"
                disabled={loading}
              >
                {loading ? (
                  <>
                    <LoaderCircle className="spin" size={18} />
                    Setting up...
                  </>
                ) : (
                  <>
                    Create my profile
                    <Sparkles size={18} />
                  </>
                )}
              </button>

              <p className="privacy-note">
                Your food preferences are used to filter recommendations.
              </p>
            </form>
          </section>
        </main>

      ) : (

        /* RESTAURANT DASHBOARD */
        <main className="dashboard" id="home">

          <section className="dashboard-hero">
            <div>
              <div className="eyebrow">
                <Sparkles size={15} />
                YOUR FOOD, YOUR WAY
              </div>

              <h1>
                What's on your
                <br />
                <span>mind today?</span>
              </h1>

              <p>
                Discover food that fits your taste and preferences.
              </p>
            </div>

            <div className="hero-food">🥗</div>
          </section>

          {/* PROFILE SUMMARY */}
          <section className="profile-summary">
            <div>
              <span>YOUR DIET</span>
              <strong>{profile.diet}</strong>
            </div>

            <div>
              <span>YOUR CITY</span>
              <strong>{profile.city}</strong>
            </div>

            <div>
              <span>YOUR BUDGET</span>
              <strong>₹{profile.budget}</strong>
            </div>

            <div>
              <span>AVOIDING</span>
              <strong>
                {profile.allergens?.length
                  ? profile.allergens.join(', ')
                  : 'No allergens'}
              </strong>
            </div>
          </section>

          {/* GENIE AI CHAT */}
          <section className="genie-chat">

            <div className="genie-chat-heading">
              <div className="genie-avatar">
                <Sparkles size={22} />
              </div>

              <div>
                <span className="section-kicker">
                  POWERED BY GEMINI AI
                </span>

                <h2>Talk to your Genie</h2>

                <p>Tell Genie what you want to eat.</p>
              </div>
            </div>

            <div className="chat-messages" aria-live="polite">
              {chatMessages.map((message, index) => (
                <div
                  key={index}
                  className={
                    message.role === 'user'
                      ? 'chat-message user-message'
                      : 'chat-message assistant-message'
                  }
                >
                  <div className="chat-message-content">
                    <strong>
                      {message.role === 'user' ? 'You' : 'Genie'}
                    </strong>

                    <p>{message.text}</p>

                    {message.tools?.length > 0 && (
                      <div className="chat-tool-info">
                        <Sparkles size={13} />

                        Used {message.tools.length} tool
                        {message.tools.length > 1 ? 's' : ''}:{' '}

                        {message.tools.map((tool) => tool.name).join(', ')}
                      </div>
                    )}

                    {message.status === 'error' && (
                      <small>Genie encountered an error.</small>
                    )}
                  </div>
                </div>
              ))}

              {chatLoading && (
                <div className="chat-message assistant-message">
                  <div className="chat-message-content">
                    <strong>Genie</strong>

                    <p>
                      <LoaderCircle className="spin" size={15} />
                      {' '}Thinking...
                    </p>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            <form
              className="genie-chat-form"
              onSubmit={handleSendMessage}
            >
              <input
                type="text"
                value={chatInput}
                onChange={(event) => setChatInput(event.target.value)}
                placeholder="Example: Find vegetarian food under ₹300..."
                maxLength={2000}
                disabled={chatLoading}
              />

              <button
                type="submit"
                disabled={chatLoading || !chatInput.trim()}
              >
                {chatLoading ? 'Wait...' : 'Send'}
                <Sparkles size={16} />
              </button>
            </form>

            <p className="chat-disclaimer">
              Genie will ask for your confirmation before placing an order.
            </p>
            {chatPreviewNotice && (
              <p className="chat-preview-notice" role="status">
                {chatPreviewNotice}
              </p>
            )}
          </section>

          {/* ORDER LIFECYCLE */}
          <section className="orders-section" aria-labelledby="orders-title">
            <div className="section-heading">
              <div>
                <span className="section-kicker">ORDER LIFECYCLE</span>
                <h2 id="orders-title">Your orders</h2>
              </div>
              <button
                className="orders-refresh"
                type="button"
                onClick={() => loadOrders(token)}
                disabled={ordersLoading}
              >
                {ordersLoading ? 'Refreshing...' : 'Refresh'}
              </button>
            </div>

            {ordersError && (
              <p className="message error-message" role="alert">
                {ordersError}
              </p>
            )}

            {ordersLoading && orders.length === 0 ? (
              <div className="loading-state">
                <LoaderCircle className="spin" size={24} />
                <p>Loading your orders...</p>
              </div>
            ) : orders.length === 0 ? (
              <div className="orders-empty">
                <ShoppingBag size={22} />
                <p>No orders yet. Your confirmed orders will appear here.</p>
              </div>
            ) : (
              <div className="orders-list">
                {orders.map((order) => {
                  const canCancel = [
                    'PLACED',
                    'ACCEPTED',
                    'PREPARING',
                  ].includes(order.status)
                  const trackingIsOpen =
                    orderTracking?.orderId === order.order_id

                  return (
                    <article className="order-card" key={order.order_id}>
                      <div className="order-card-top">
                        <div>
                          <span className="order-date">
                            {new Date(order.created_at).toLocaleString()}
                          </span>
                          <h3>{order.item_count} items</h3>
                        </div>
                        <span
                          className={`order-status status-${order.status.toLowerCase()}`}
                        >
                          {order.status}
                        </span>
                      </div>

                      <div className="order-total-row">
                        <span>
                          Total ₹{Number(order.grand_total).toFixed(2)}
                          {' · '}Delivery ₹
                          {Number(order.delivery_fee).toFixed(2)}
                        </span>
                        <span>
                          Updated {new Date(order.updated_at).toLocaleString()}
                        </span>
                      </div>

                      <div className="order-actions">
                        <button
                          type="button"
                          onClick={() => toggleOrderTracking(order.order_id)}
                        >
                          {trackingIsOpen ? 'Hide status history' : 'Track order'}
                        </button>
                        {canCancel && (
                          <button
                            className="cancel-order-button"
                            type="button"
                            onClick={() => handleCancelOrder(order)}
                          >
                            Cancel order
                          </button>
                        )}
                      </div>

                      {trackingIsOpen && (
                        <div className="order-tracking" aria-live="polite">
                          {orderTracking.loading ? (
                            <p>Loading status history...</p>
                          ) : orderTracking.error ? (
                            <p className="error-text">{orderTracking.error}</p>
                          ) : (
                            <ol>
                              {(orderTracking.data?.history || []).map(
                                (entry) => (
                                  <li key={entry.id}>
                                    <strong>{entry.new_status}</strong>
                                    <span>
                                      {new Date(
                                        entry.changed_at,
                                      ).toLocaleString()}
                                    </span>
                                    {entry.note && <small>{entry.note}</small>}
                                  </li>
                                ),
                              )}
                            </ol>
                          )}
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>
            )}
          </section>

          {/* RESTAURANT LIST */}
          <section className="restaurant-section">

            <div className="section-heading">
              <div>
                <span className="section-kicker">
                  EXPLORE NEAR YOU
                </span>

                <h2>Restaurants you'll love</h2>
              </div>

              <span className="result-count">
                {restaurants.length} restaurants
              </span>
            </div>

            <form className="search-bar" onSubmit={handleSearch}>
              <Search size={19} />

              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search by cuisine, e.g. Indian, Chinese..."
              />

              <button type="submit" disabled={loading}>
                {loading ? 'Searching...' : 'Search'}
              </button>
            </form>

            {error && (
              <p className="message error-message">{error}</p>
            )}

            {loading ? (
              <div className="loading-state">
                <LoaderCircle className="spin" size={28} />
                <p>Finding delicious options for you...</p>
              </div>

            ) : restaurants.length === 0 ? (
              <div className="empty-state">
                <span>🍽️</span>
                <h3>No restaurants found</h3>
                <p>
                  Try another cuisine or check your selected city.
                </p>
              </div>

            ) : (
              <div className="restaurant-grid">
                {restaurants.map((restaurant) => (
                  <article
                    className="restaurant-card"
                    key={restaurant.id}
                  >
                    <div className="restaurant-visual">
                      <span className="restaurant-emoji">🍲</span>

                      <span
                        className={
                          restaurant.is_open
                            ? 'open-label is-open'
                            : 'open-label is-closed'
                        }
                      >
                        {restaurant.is_open ? 'Open' : 'Closed'}
                      </span>
                    </div>

                    <div className="restaurant-info">
                      <div className="restaurant-title-row">
                        <h3>{restaurant.name}</h3>

                        {restaurant.rating != null && (
                          <span className="rating">
                            <Star size={14} fill="currentColor" />
                            {Number(restaurant.rating).toFixed(1)}
                          </span>
                        )}
                      </div>

                      <p className="restaurant-cuisine">
                        {restaurant.cuisine} · {restaurant.city}
                      </p>

                      <div className="restaurant-meta">
                        <span>
                          <Clock size={14} />
                          {restaurant.open_hours || 'Hours not listed'}
                        </span>

                        <span>
                          Price band: {restaurant.price_band ?? 'N/A'}
                        </span>
                      </div>

                      <button
                        className="menu-button"
                        type="button"
                        disabled={!restaurant.is_open}
                        onClick={() => openRestaurant(restaurant)}
                      >
                        Explore restaurant <span>→</span>
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        </main>
      )}

      {/* RESTAURANT MENU MODAL */}
      {selectedRestaurant && (
        <div
          className="menu-overlay"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeRestaurantMenu()
            }
          }}
        >
          <section
            className="menu-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="menu-title"
          >
            <div className="menu-modal-header">
              <div>
                <span className="section-kicker">
                  RESTAURANT MENU
                </span>

                <h2 id="menu-title">
                  {selectedRestaurant.name}
                </h2>

                <p>
                  {selectedRestaurant.cuisine} · {selectedRestaurant.city}
                </p>
              </div>

              <button
                type="button"
                className="menu-close"
                onClick={closeRestaurantMenu}
                aria-label="Close menu"
              >
                ×
              </button>
            </div>

            {menuError && (
              <p className="message error-message">{menuError}</p>
            )}

            {cartMessage && (
              <p className="message success-message">{cartMessage}</p>
            )}

            {menuLoading ? (
              <div className="loading-state">
                <LoaderCircle className="spin" size={28} />
                <p>Loading delicious dishes...</p>
              </div>

            ) : (
              <>
                <div className="dish-list">

                  {menuDishes.length === 0 ? (
                    <div className="empty-state">
                      <span>🍽️</span>
                      <h3>No dishes available</h3>
                      <p>
                        This restaurant has no matching dishes right now.
                      </p>
                    </div>

                  ) : (
                    menuDishes.map((dish) => (
                      <article className="dish-card" key={dish.id}>
                        <div className="dish-info">
                          <h3>{dish.name}</h3>

                          <p>
                            {dish.veg_type === 'veg'
                              ? '🥬 Vegetarian'
                              : dish.veg_type === 'egg'
                                ? '🥚 Contains egg'
                                : '🍗 Non-vegetarian'}

                            {dish.jain_friendly
                              ? ' · Jain-friendly'
                              : ''}
                          </p>

                          <div className="dish-details">
                            <span>
                              ₹{Number(dish.price).toFixed(2)}
                            </span>

                            <span>
                              <Clock size={13} />
                              {dish.prep_minutes} min
                            </span>

                            {dish.rating != null && (
                              <span>
                                <Star size={13} fill="currentColor" />
                                {Number(dish.rating).toFixed(1)}
                              </span>
                            )}
                          </div>

                          {dish.allergens?.length > 0 && (
                            <p className="dish-allergens">
                              Allergens: {dish.allergens.join(', ')}
                            </p>
                          )}
                        </div>

                        <button
                          type="button"
                          className="add-cart-button"
                          disabled={
                            cartLoading || !selectedRestaurant.is_open
                          }
                          onClick={() => handleAddToCart(dish)}
                        >
                          {cartLoading ? 'Adding...' : '+ Add'}
                        </button>
                      </article>
                    ))
                  )}
                </div>

                {/* CART SUMMARY */}
                <div className="cart-summary">
                  <div>
                    <h3>
                      <ShoppingBag size={18} />
                      Your cart
                    </h3>

                    <p>
                      {cart?.items?.length || 0} items
                    </p>
                  </div>

                  <div className="cart-total">
                    <span>Subtotal</span>

                    <strong>
                      ₹{Number(cart?.subtotal || 0).toFixed(2)}
                    </strong>
                  </div>
                </div>

                {cart?.budget_exceeded && (
                  <p className="message error-message">
                    Your cart subtotal exceeds your selected budget of ₹
                    {cart.budget}.
                  </p>
                )}

                {cart?.items?.length > 0 && (
                  <div className="cart-items">
                    {cart.items.map((item) => (
                      <div className="cart-item-row" key={item.id}>
                        <div className="cart-item-details">
                          <strong>{item.dish_name}</strong>
                          <span>
                            ₹{Number(item.unit_price).toFixed(2)} each
                          </span>
                        </div>

                        <div
                          className="cart-item-controls"
                          aria-label={`Controls for ${item.dish_name}`}
                        >
                          <button
                            type="button"
                            disabled={
                              cartMutationLoading === item.dish_id ||
                              item.quantity <= 1
                            }
                            onClick={() =>
                              handleUpdateCartQuantity(
                                item,
                                item.quantity - 1,
                              )
                            }
                            aria-label={`Decrease ${item.dish_name} quantity`}
                          >
                            −
                          </button>
                          <span aria-live="polite">{item.quantity}</span>
                          <button
                            type="button"
                            disabled={cartMutationLoading === item.dish_id}
                            onClick={() =>
                              handleUpdateCartQuantity(
                                item,
                                item.quantity + 1,
                              )
                            }
                            aria-label={`Increase ${item.dish_name} quantity`}
                          >
                            +
                          </button>
                          <button
                            type="button"
                            className="remove-cart-item"
                            disabled={cartMutationLoading === item.dish_id}
                            onClick={() => handleRemoveCartItem(item)}
                          >
                            Remove
                          </button>
                        </div>

                        <strong className="cart-item-line-total">
                          ₹{Number(item.line_total).toFixed(2)}
                        </strong>
                      </div>
                    ))}

                    <button
                      type="button"
                      className="clear-cart-button"
                      disabled={cartMutationLoading === 'clear'}
                      onClick={handleClearCart}
                    >
                      {cartMutationLoading === 'clear'
                        ? 'Clearing...'
                        : 'Clear cart'}
                    </button>
                  </div>
                )}

                <div className="checkout-section">
                  <div className="checkout-heading">
                    <div>
                      <span className="section-kicker">SAFE CHECKOUT</span>
                      <h3>Preview before placement</h3>
                    </div>
                    <button
                      type="button"
                      className="preview-order-button"
                      disabled={
                        !cart?.items?.length ||
                        checkoutLoading ||
                        placingOrder
                      }
                      onClick={handleCreatePreview}
                    >
                      {checkoutLoading
                        ? 'Creating preview...'
                        : 'Create order preview'}
                    </button>
                  </div>

                  {!cart?.items?.length && (
                    <p className="message error-message">
                      Your cart is empty. Add a dish before creating a preview.
                    </p>
                  )}

                  {checkoutError && (
                    <p className="message error-message" role="alert">
                      {checkoutError}
                    </p>
                  )}

                  {placedOrder && (
                    <div className="placed-order-success" role="status">
                      <strong>Order placed successfully</strong>
                      <p>
                        Order {placedOrder.order_id} is now{' '}
                        {placedOrder.status}. Use Your orders to track it.
                      </p>
                    </div>
                  )}

                  {checkoutPreview && (
                    <div className="checkout-preview" aria-live="polite">
                      <div className="preview-summary">
                        <div>
                          <span>Subtotal</span>
                          <strong>
                            ₹{Number(checkoutPreview.subtotal).toFixed(2)}
                          </strong>
                        </div>
                        <div>
                          <span>Delivery charges</span>
                          <strong>
                            ₹{Number(checkoutPreview.delivery_fee).toFixed(2)}
                          </strong>
                        </div>
                        <div className="preview-grand-total">
                          <span>Final payable amount</span>
                          <strong>
                            ₹{Number(checkoutPreview.grand_total).toFixed(2)}
                          </strong>
                        </div>
                      </div>

                      <div className="preview-items">
                        {checkoutPreview.items.map((item) => (
                          <div key={item.dish_id}>
                            <span>
                              {item.dish_name} × {item.quantity}
                            </span>
                            <strong>
                              ₹{Number(item.line_total).toFixed(2)}
                            </strong>
                          </div>
                        ))}
                      </div>

                      <p>
                        Preview expires at{' '}
                        {new Date(checkoutPreview.expires_at).toLocaleString()}
                        {checkoutPreviewExpired
                          ? ' — this preview has expired.'
                          : '.'}
                      </p>

                      {checkoutPreview.budget_exceeded && (
                        <p className="message error-message">
                          This preview exceeds the applicable budget of ₹
                          {Number(checkoutPreview.user_budget).toFixed(2)}.
                          It cannot be placed.
                        </p>
                      )}

                      {checkoutPreview.high_value_confirmation_required && (
                        <label className="confirmation-check">
                          <input
                            type="checkbox"
                            checked={checkoutHighConfirmed}
                            disabled={
                              checkoutPreviewExpired ||
                              checkoutPreview.budget_exceeded ||
                              placingOrder
                            }
                            onChange={(event) =>
                              setCheckoutHighConfirmed(event.target.checked)
                            }
                          />
                          I additionally confirm this order above ₹2,000.
                        </label>
                      )}

                      <label className="confirmation-check">
                        <input
                          type="checkbox"
                          checked={checkoutConfirmed}
                          disabled={
                            checkoutPreviewExpired ||
                            checkoutPreview.budget_exceeded ||
                            placingOrder
                          }
                          onChange={(event) =>
                            setCheckoutConfirmed(event.target.checked)
                          }
                        />
                        I explicitly confirm this preview.
                      </label>

                      <button
                        type="button"
                        className="place-order-button"
                        disabled={
                          checkoutPreviewExpired ||
                          checkoutPreview.budget_exceeded ||
                          !checkoutConfirmed ||
                          (checkoutPreview.high_value_confirmation_required &&
                            !checkoutHighConfirmed) ||
                          placingOrder
                        }
                        onClick={handlePlaceOrder}
                      >
                        {placingOrder
                          ? 'Confirming and placing...'
                          : 'Place confirmed order'}
                      </button>
                    </div>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      )}

      {cityModalOpen && (
        <div
          className="city-modal-overlay"
          onMouseDown={(event) => {
            if (
              event.target === event.currentTarget &&
              !citySaving
            ) {
              setCityModalOpen(false)
            }
          }}
        >
          <section
            className="city-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="city-modal-title"
          >
            <div className="city-modal-header">
              <div>
                <h2 id="city-modal-title">Choose your delivery city</h2>
                <p>Select a city where Twiggy Genie is available.</p>
              </div>

              <button
                type="button"
                className="menu-close"
                aria-label="Close city selector"
                disabled={citySaving}
                onClick={() => setCityModalOpen(false)}
              >
                ?
              </button>
            </div>

            <label className="city-search-label" htmlFor="city-search">
              Search cities
            </label>

            <input
              id="city-search"
              className="city-search-input"
              type="search"
              placeholder="Type a city name..."
              value={citySearch}
              onChange={(event) => setCitySearch(event.target.value)}
              disabled={citySaving}
            />

            <div className="city-options">
              {filteredCities.map((city) => (
                <button
                  key={city}
                  type="button"
                  className={`city-option ${
                    profile?.city === city ? 'selected' : ''
                  }`}
                  disabled={citySaving}
                  onClick={() => handleCityChange(city)}
                >
                  <span>{city}</span>
                  <span>
                    {profile?.city === city
                      ? 'Current city'
                      : '20 restaurants'}
                  </span>
                </button>
              ))}

              {filteredCities.length === 0 && (
                <p className="city-empty">No supported city found.</p>
              )}
            </div>

            {cityError && (
              <p className="message error-message" role="alert">
                {cityError}
              </p>
            )}

            {citySaving && (
              <p className="city-saving" role="status">
                Saving your delivery city...
              </p>
            )}
          </section>
        </div>
      )}

      {/* FOOTER */}
      <footer className="footer">
        <span>© 2026 Twiggy Genie</span>

        <span>
          Made for smarter food choices
          <span className="footer-heart"> ♥</span>
        </span>
      </footer>
    </div>
  )
}

export default App

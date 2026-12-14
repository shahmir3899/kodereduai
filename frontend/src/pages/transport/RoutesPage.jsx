import { Fragment, useState, useMemo } from 'react'
import Modal from '../../components/ui/Modal'
import Field from '../../components/ui/Field'
import { TONE } from '../../components/ui/statusTones'
import PageHeader from '../../components/ui/PageHeader'
import LoadingState from '../../components/ui/LoadingState'
import EmptyState from '../../components/ui/EmptyState'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { transportApi } from '../../services/api'
import { useAuth } from '../../contexts/AuthContext'
import { useToast } from '../../components/Toast'
import { getErrorMessage } from '../../utils/errorUtils'
import { canManageTransport } from './transportAccess'
import LocationPickerMap from '../../components/LocationPickerMap'
import RouteMapView from '../../components/RouteMapView'
import { useEscapeKey } from '../../hooks/useEscapeKey'
import { RouteCard, ViewToggle } from '../../components/cards'
import { useViewPreference } from '../../hooks/useViewPreference'

function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371
  const toRad = (v) => (v * Math.PI) / 180
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a))
}

function CapacityBadge({ students, capacity }) {
  if (!capacity) return <span className="text-gray-400">--</span>
  const pct = capacity > 0 ? (students / capacity) * 100 : 0
  const color = pct > 90 ? TONE.danger : pct > 70 ? TONE.warning : TONE.success
  return <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium ${color}`}>{students}/{capacity}</span>
}

const emptyRouteForm = {
  name: '',
  description: '',
  start_location: '',
  end_location: '',
  start_latitude: null,
  start_longitude: null,
  end_latitude: null,
  end_longitude: null,
  distance_km: '',
  estimated_duration_minutes: '',
}

const emptyStopForm = {
  name: '',
  address: '',
  latitude: null,
  longitude: null,
  stop_order: '',
  pickup_time: '',
  drop_time: '',
}

// The API sends 07:45:00; the seconds are noise on a timetable.
const hhmm = (t) => (t ? t.slice(0, 5) : '--')

export default function RoutesPage() {
  const { effectiveRole } = useAuth()
  const canManage = canManageTransport(effectiveRole)
  const queryClient = useQueryClient()
  const toast = useToast()

  const [showModal, setShowModal] = useState(false)
  const [editingRoute, setEditingRoute] = useState(null)
  const [routeForm, setRouteForm] = useState(emptyRouteForm)
  const [deleteConfirm, setDeleteConfirm] = useState(null)
  const [deleteStopConfirm, setDeleteStopConfirm] = useState(null)
  const [expandedRoute, setExpandedRoute] = useState(null)
  const [view, setView] = useViewPreference('transport-routes')
  const [showStopModal, setShowStopModal] = useState(false)
  const [editingStop, setEditingStop] = useState(null)
  const [stopForm, setStopForm] = useState(emptyStopForm)
  const [stopRouteId, setStopRouteId] = useState(null)

  // Fetch routes
  const { data: routesData, isLoading, error } = useQuery({
    queryKey: ['transport-routes'],
    queryFn: () => transportApi.getRoutes({ page_size: 9999 }),
  })

  // Fetch stops for expanded route
  const { data: stopsData, isLoading: stopsLoading } = useQuery({
    queryKey: ['transport-stops', expandedRoute],
    queryFn: () => transportApi.getStops({ route: expandedRoute, page_size: 9999 }),
    enabled: !!expandedRoute,
  })

  // Route mutations
  const createRouteMutation = useMutation({
    mutationFn: (data) => transportApi.createRoute(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      queryClient.invalidateQueries({ queryKey: ['transport-dashboard'] })
      toast.showSuccess('Route created')
      closeRouteModal()
    },
  })

  const updateRouteMutation = useMutation({
    mutationFn: ({ id, data }) => transportApi.updateRoute(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      queryClient.invalidateQueries({ queryKey: ['transport-dashboard'] })
      toast.showSuccess('Route updated')
      closeRouteModal()
    },
  })

  const deleteRouteMutation = useMutation({
    mutationFn: (id) => transportApi.deleteRoute(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      queryClient.invalidateQueries({ queryKey: ['transport-dashboard'] })
      toast.showSuccess('Route deleted')
      setDeleteConfirm(null)
    },
    onError: (err) => { toast.showError(getErrorMessage(err, 'Failed to delete route')); setDeleteConfirm(null) },
  })

  const duplicateRouteMutation = useMutation({
    mutationFn: (id) => transportApi.duplicateRoute(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      queryClient.invalidateQueries({ queryKey: ['transport-dashboard'] })
      toast.showSuccess('Route duplicated')
    },
    onError: (err) => toast.showError(getErrorMessage(err, 'Failed to duplicate route')),
  })

  // Stop mutations
  const createStopMutation = useMutation({
    mutationFn: (data) => transportApi.createStop(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-stops', expandedRoute] })
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      toast.showSuccess('Stop added')
      closeStopModal()
    },
  })

  const updateStopMutation = useMutation({
    mutationFn: ({ id, data }) => transportApi.updateStop(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-stops', expandedRoute] })
      toast.showSuccess('Stop updated')
      closeStopModal()
    },
  })

  const deleteStopMutation = useMutation({
    mutationFn: (id) => transportApi.deleteStop(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transport-stops', expandedRoute] })
      queryClient.invalidateQueries({ queryKey: ['transport-routes'] })
      toast.showSuccess('Stop deleted')
      setDeleteStopConfirm(null)
    },
    onError: (err) => { toast.showError(getErrorMessage(err, 'Failed to delete stop')); setDeleteStopConfirm(null) },
  })

  const routes = routesData?.data?.results || routesData?.data || []
  const stops = stopsData?.data?.results || stopsData?.data || []
  const sortedStops = useMemo(
    () => [...stops].sort((a, b) => (a.stop_order || 0) - (b.stop_order || 0)),
    [stops],
  )

  // Route modal handlers
  const openAddRouteModal = () => {
    setEditingRoute(null)
    setRouteForm(emptyRouteForm)
    setShowModal(true)
  }

  const openEditRouteModal = (route) => {
    setEditingRoute(route)
    setRouteForm({
      name: route.name || '',
      description: route.description || '',
      start_location: route.start_location || '',
      end_location: route.end_location || '',
      start_latitude: route.start_latitude ? parseFloat(route.start_latitude) : null,
      start_longitude: route.start_longitude ? parseFloat(route.start_longitude) : null,
      end_latitude: route.end_latitude ? parseFloat(route.end_latitude) : null,
      end_longitude: route.end_longitude ? parseFloat(route.end_longitude) : null,
      distance_km: route.distance_km || '',
      estimated_duration_minutes: route.estimated_duration_minutes || '',
    })
    setShowModal(true)
  }

  const closeRouteModal = () => {
    setShowModal(false)
    setEditingRoute(null)
    setRouteForm(emptyRouteForm)
  }

  const routeFormValid = !!routeForm.name.trim() && !!routeForm.start_location.trim()
    && !!routeForm.end_location.trim() && !!String(routeForm.estimated_duration_minutes).trim()

  const handleRouteSubmit = () => {
    if (!routeFormValid) return

    const payload = {
      ...routeForm,
      distance_km: routeForm.distance_km ? parseFloat(routeForm.distance_km) : null,
      estimated_duration_minutes: routeForm.estimated_duration_minutes ? parseInt(routeForm.estimated_duration_minutes) : null,
    }

    if (editingRoute) {
      updateRouteMutation.mutate({ id: editingRoute.id, data: payload })
    } else {
      createRouteMutation.mutate(payload)
    }
  }

  // Stop modal handlers
  const openAddStopModal = (routeId) => {
    setEditingStop(null)
    setStopRouteId(routeId)
    setStopForm({
      ...emptyStopForm,
      stop_order: (Math.max(0, ...stops.map((s) => s.stop_order || 0)) + 1).toString(),
    })
    setShowStopModal(true)
  }

  const openEditStopModal = (stop) => {
    setEditingStop(stop)
    setStopRouteId(stop.route)
    setStopForm({
      name: stop.name || '',
      address: stop.address || '',
      latitude: stop.latitude ? parseFloat(stop.latitude) : null,
      longitude: stop.longitude ? parseFloat(stop.longitude) : null,
      stop_order: stop.stop_order?.toString() || '',
      pickup_time: stop.pickup_time || '',
      drop_time: stop.drop_time || '',
    })
    setShowStopModal(true)
  }

  const closeStopModal = () => {
    setShowStopModal(false)
    setEditingStop(null)
    setStopForm(emptyStopForm)
    setStopRouteId(null)
  }

  useEscapeKey(closeRouteModal, showModal)
  useEscapeKey(() => setDeleteConfirm(null), !!deleteConfirm)
  useEscapeKey(closeStopModal, showStopModal)
  useEscapeKey(() => setDeleteStopConfirm(null), !!deleteStopConfirm)

  const stopFormValid = !!stopForm.name.trim() && !!stopForm.pickup_time && !!stopForm.drop_time

  const handleStopSubmit = () => {
    if (!stopFormValid) return

    const payload = {
      ...stopForm,
      route: stopRouteId,
      stop_order: stopForm.stop_order ? parseInt(stopForm.stop_order) : 1,
    }

    if (editingStop) {
      updateStopMutation.mutate({ id: editingStop.id, data: payload })
    } else {
      createStopMutation.mutate(payload)
    }
  }

  const toggleExpand = (routeId) => {
    setExpandedRoute(expandedRoute === routeId ? null : routeId)
  }

  // Shared between the table's expanded row and the card view's expanded
  // body — same stop list, same map, same per-stop actions either way.
  const renderStopsForRoute = (route) => (
    <>
      {!stopsLoading && <RouteMapView route={route} stops={stops} />}
      {stopsLoading ? (
        <LoadingState label="Loading stops..." compact />
      ) : stops.length === 0 ? (
        <p className="text-xs text-gray-400 py-2">No stops added yet.</p>
      ) : (
        <div className="space-y-2 mt-2">
          {sortedStops.map((stop) => (
            <div key={stop.id} className="flex items-center justify-between bg-white p-2 rounded border border-gray-100">
              <div className="min-w-0">
                <p className="text-xs font-medium text-gray-900">#{stop.stop_order} {stop.name}</p>
                <p className="text-xs text-gray-500">{stop.address || '--'}</p>
                <p className="text-xs text-gray-400">Pickup: {hhmm(stop.pickup_time)} | Drop: {hhmm(stop.drop_time)}</p>
              </div>
              <div className="flex gap-2 flex-none ml-2">
                {canManage && <button onClick={() => openEditStopModal(stop)} className="text-xs text-blue-600 font-medium">Edit</button>}
                {canManage && <button onClick={() => setDeleteStopConfirm(stop)} className="text-xs text-red-600 font-medium">Delete</button>}
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )

  if (error) {
    return (
      <div className="card text-center py-12">
        <svg className="w-12 h-12 text-red-400 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
        <h3 className="text-lg font-medium text-gray-900 mb-2">Failed to load routes</h3>
        <p className="text-gray-500">{error.response?.data?.detail || error.message || 'Something went wrong.'}</p>
      </div>
    )
  }

  return (
    <div>
      <PageHeader title="Transport Routes" subtitle="Manage routes and their stops" className="mb-6" actions={canManage ? (
        <button onClick={openAddRouteModal} className="btn btn-primary">
          Add Route
        </button>
      ) : null} />

      <div className="card">
        {isLoading ? (
          <div className="text-center py-8">
            <LoadingState label="Loading routes..." compact />
          </div>
        ) : routes.length === 0 ? (
          <div className="card p-4 sm:p-6">
            <div className="flex items-center gap-3 flex-wrap">
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-blue-100 text-blue-700 ring-2 ring-blue-300">
                <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-blue-500 text-white">1</span>
                Create Route
              </div>
              <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
                <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">2</span>
                Add Stops
              </div>
              <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
                <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">3</span>
                Assign Students
              </div>
            </div>
            <p className="text-sm text-gray-500 mt-3">No routes yet.{canManage && ' Click "Add Route" to create your first one.'}</p>
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 mt-3">
              <p className="text-xs text-blue-700">
                <span className="font-semibold">Tip:</span> Add pickup/drop-off stops with times to build your bus schedule.
              </p>
            </div>
          </div>
        ) : (
          <>
            <div className="flex justify-end mb-3">
              <ViewToggle view={view} onChange={setView} />
            </div>

            {view === 'cards' && (
            <div className="flex flex-col gap-3">
              {routes.map((route) => (
                <RouteCard
                  key={route.id}
                  title={route.name}
                  meta={`${route.start_location || 'Start'} → ${route.end_location || 'End'}`}
                  open={expandedRoute === route.id}
                  onToggle={() => toggleExpand(route.id)}
                  onAddStop={canManage ? () => openAddStopModal(route.id) : undefined}
                  actions={canManage ? [
                    { label: 'Edit', onClick: () => openEditRouteModal(route) },
                    { label: 'Duplicate', tone: 'success', onClick: () => duplicateRouteMutation.mutate(route.id), disabled: duplicateRouteMutation.isPending },
                    { label: 'Delete', tone: 'danger', onClick: () => setDeleteConfirm(route) },
                  ] : []}
                  renderStops={() => renderStopsForRoute(route)}
                  stats={[
                    ...(route.distance_km ? [{ label: 'Distance', value: `${route.distance_km} km` }] : []),
                    ...(route.estimated_duration_minutes ? [{ label: 'Duration', value: `${route.estimated_duration_minutes} min` }] : []),
                    { label: 'Stops', value: route.stops_count || 0 },
                  ]}
                />
              ))}
            </div>
            )}

            {view === 'table' && (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Name</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Start Location</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">End Location</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Distance</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Duration</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Stops</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Capacity</th>
                    <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {routes.map((route) => (
                    <Fragment key={route.id}>
                      <tr className="hover:bg-gray-50">
                        <td className="px-4 py-3 text-sm font-medium text-gray-900">{route.name}</td>
                        <td className="px-4 py-3 text-sm text-gray-500">{route.start_location || '--'}</td>
                        <td className="px-4 py-3 text-sm text-gray-500">{route.end_location || '--'}</td>
                        <td className="px-4 py-3 text-sm text-gray-500">{route.distance_km ? `${route.distance_km} km` : '--'}</td>
                        <td className="px-4 py-3 text-sm text-gray-500">{route.estimated_duration_minutes ? `${route.estimated_duration_minutes} min` : '--'}</td>
                        <td className="px-4 py-3 text-sm text-gray-500">{route.stops_count || 0}</td>
                        <td className="px-4 py-3"><CapacityBadge students={route.students_count || 0} capacity={route.total_capacity} /></td>
                        <td className="px-4 py-3 text-right">
                          <button
                            onClick={() => toggleExpand(route.id)}
                            className="text-sm text-primary-600 hover:text-primary-800 font-medium mr-3"
                          >
                            {expandedRoute === route.id ? 'Hide Stops' : 'Stops'}
                          </button>
                          {canManage && (
                            <>
                              <button
                                onClick={() => openEditRouteModal(route)}
                                className="text-sm text-blue-600 hover:text-blue-800 font-medium mr-3"
                              >
                                Edit
                              </button>
                              <button
                                onClick={() => duplicateRouteMutation.mutate(route.id)}
                                disabled={duplicateRouteMutation.isPending}
                                className="text-sm text-emerald-600 hover:text-emerald-800 font-medium mr-3"
                              >
                                Duplicate
                              </button>
                              <button
                                onClick={() => setDeleteConfirm(route)}
                                className="text-sm text-red-600 hover:text-red-800 font-medium"
                              >
                                Delete
                              </button>
                            </>
                          )}
                        </td>
                      </tr>

                      {/* Expanded stops row */}
                      {expandedRoute === route.id && (
                        <tr>
                          <td colSpan={8} className="px-4 py-0">
                            <div className="bg-gray-50 rounded-lg p-4 my-2 border border-gray-200">
                              <div className="flex items-center justify-between mb-3">
                                <h4 className="text-sm font-semibold text-gray-700">Stops for {route.name}</h4>
                                {canManage && (
                                  <button
                                    onClick={() => openAddStopModal(route.id)}
                                    className="text-sm text-primary-600 hover:text-primary-700 font-medium"
                                  >
                                    + Add Stop
                                  </button>
                                )}
                              </div>

                              {!stopsLoading && <RouteMapView route={route} stops={stops} />}

                              {stopsLoading ? (
                                <div className="text-center py-4">
                                  <LoadingState label="Loading stops..." compact />
                                </div>
                              ) : stops.length === 0 ? (
                                <EmptyState title="No stops added to this route yet." compact />
                              ) : (
                                <table className="min-w-full divide-y divide-gray-200">
                                  <thead className="bg-white">
                                    <tr>
                                      <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Order</th>
                                      <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Stop Name</th>
                                      <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Address</th>
                                      <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Pickup Time</th>
                                      <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 uppercase">Drop Time</th>
                                      <th className="px-3 py-2 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-gray-100">
                                    {sortedStops.map((stop) => (
                                      <tr key={stop.id} className="hover:bg-white">
                                        <td className="px-3 py-2 text-sm text-gray-500">{stop.stop_order || '--'}</td>
                                        <td className="px-3 py-2 text-sm font-medium text-gray-900">{stop.name}</td>
                                        <td className="px-3 py-2 text-sm text-gray-500">{stop.address || '--'}</td>
                                        <td className="px-3 py-2 text-sm text-gray-500">{hhmm(stop.pickup_time)}</td>
                                        <td className="px-3 py-2 text-sm text-gray-500">{hhmm(stop.drop_time)}</td>
                                        <td className="px-3 py-2 text-right">
                                          {canManage && (
                                            <>
                                              <button
                                                onClick={() => openEditStopModal(stop)}
                                                className="text-xs text-blue-600 hover:text-blue-800 font-medium mr-2"
                                              >
                                                Edit
                                              </button>
                                              <button
                                                onClick={() => setDeleteStopConfirm(stop)}
                                                className="text-xs text-red-600 hover:text-red-800 font-medium"
                                              >
                                                Delete
                                              </button>
                                            </>
                                          )}
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </>
        )}
      </div>

      {/* Route Create/Edit Modal */}
      {showModal && (
        <Modal open  size="lg" closeOnBackdrop={false}>
            <h2 className="text-xl font-bold text-gray-900 mb-4">
              {editingRoute ? 'Edit Route' : 'Create Route'}
            </h2>

            <div className="space-y-4">
              <Field label="Route Name" required>
<input
                  type="text"
                  className="input"
                  placeholder="e.g. Route A - North Sector"
                  value={routeForm.name}
                  onChange={(e) => setRouteForm({ ...routeForm, name: e.target.value })}
                />
</Field>

              <div>
                <label className="label" htmlFor="route-description">Description</label>
                <textarea
                  id="route-description"
                  className="input"
                  rows={2}
                  placeholder="Optional description"
                  value={routeForm.description}
                  onChange={(e) => setRouteForm({ ...routeForm, description: e.target.value })}
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Field label="Start Location" required>
<input
                    type="text"
                    className="input"
                    placeholder="e.g. Main Campus"
                    value={routeForm.start_location}
                    onChange={(e) => setRouteForm({ ...routeForm, start_location: e.target.value })}
                  />
</Field>
                <Field label="End Location" required>
<input
                    type="text"
                    className="input"
                    placeholder="e.g. DHA Phase 6"
                    value={routeForm.end_location}
                    onChange={(e) => setRouteForm({ ...routeForm, end_location: e.target.value })}
                  />
</Field>
              </div>

              {/* Start Point Map */}
              <div>
                <label className="label">Start Point on Map</label>
                <p className="text-xs text-gray-400 mb-1">Click to set the start point</p>
                <LocationPickerMap
                  latitude={routeForm.start_latitude}
                  longitude={routeForm.start_longitude}
                  onChange={(lat, lng) => setRouteForm({ ...routeForm, start_latitude: lat, start_longitude: lng })}
                  height="180px"
                />
                {routeForm.start_latitude && (
                  <p className="text-xs text-gray-500 mt-1">
                    {routeForm.start_latitude}, {routeForm.start_longitude}
                    <button
                      type="button"
                      onClick={() => setRouteForm({ ...routeForm, start_latitude: null, start_longitude: null })}
                      className="ml-2 text-red-500 hover:text-red-700"
                    >
                      Clear
                    </button>
                  </p>
                )}
              </div>

              {/* End Point Map */}
              <div>
                <label className="label">End Point on Map</label>
                <p className="text-xs text-gray-400 mb-1">Click to set the end point</p>
                <LocationPickerMap
                  latitude={routeForm.end_latitude}
                  longitude={routeForm.end_longitude}
                  onChange={(lat, lng) => setRouteForm({ ...routeForm, end_latitude: lat, end_longitude: lng })}
                  height="180px"
                />
                {routeForm.end_latitude && (
                  <p className="text-xs text-gray-500 mt-1">
                    {routeForm.end_latitude}, {routeForm.end_longitude}
                    <button
                      type="button"
                      onClick={() => setRouteForm({ ...routeForm, end_latitude: null, end_longitude: null })}
                      className="ml-2 text-red-500 hover:text-red-700"
                    >
                      Clear
                    </button>
                  </p>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="label" htmlFor="route-distance">
                    Distance (km)
                    {routeForm.start_latitude && routeForm.end_latitude && (
                      <button
                        type="button"
                        onClick={() => {
                          const dist = haversineKm(
                            routeForm.start_latitude, routeForm.start_longitude,
                            routeForm.end_latitude, routeForm.end_longitude
                          )
                          setRouteForm({ ...routeForm, distance_km: dist.toFixed(1) })
                        }}
                        className="ml-2 text-xs text-primary-600 hover:text-primary-800 font-normal"
                      >
                        Auto-calculate
                      </button>
                    )}
                  </label>
                  <input
                    id="route-distance"
                    type="number"
                    step="0.1"
                    min="0"
                    className="input"
                    placeholder="e.g. 15.5"
                    value={routeForm.distance_km}
                    onChange={(e) => setRouteForm({ ...routeForm, distance_km: e.target.value })}
                  />
                </div>
                <Field label="Estimated Duration (minutes)" required>
<input
                    type="number"
                    min="1"
                    className="input"
                    placeholder="e.g. 45"
                    value={routeForm.estimated_duration_minutes}
                    onChange={(e) => setRouteForm({ ...routeForm, estimated_duration_minutes: e.target.value })}
                  />
</Field>
              </div>
            </div>

            {(createRouteMutation.isError || updateRouteMutation.isError) && (
              <div className="mt-4 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                {getErrorMessage(createRouteMutation.error || updateRouteMutation.error, 'Failed to save route. Please try again.')}
              </div>
            )}

            <div className="flex justify-end space-x-3 mt-6">
              <button onClick={closeRouteModal} className="btn btn-secondary">
                Cancel
              </button>
              <button
                onClick={handleRouteSubmit}
                disabled={createRouteMutation.isPending || updateRouteMutation.isPending || !routeFormValid}
                className="btn btn-primary"
              >
                {(createRouteMutation.isPending || updateRouteMutation.isPending)
                  ? 'Saving...'
                  : editingRoute ? 'Save Changes' : 'Create Route'}
              </button>
            </div>
          </Modal>
      )}

      {/* Stop Create/Edit Modal */}
      {showStopModal && (
        <Modal open  size="lg" closeOnBackdrop={false}>
            <h2 className="text-xl font-bold text-gray-900 mb-4">
              {editingStop ? 'Edit Stop' : 'Add Stop'}
            </h2>

            <div className="space-y-4">
              <Field label="Stop Name" required>
<input
                  type="text"
                  className="input"
                  placeholder="e.g. Main Gate, Sector F"
                  value={stopForm.name}
                  onChange={(e) => setStopForm({ ...stopForm, name: e.target.value })}
                />
</Field>

              <Field label="Address">
<input
                  type="text"
                  className="input"
                  placeholder="Full address"
                  value={stopForm.address}
                  onChange={(e) => setStopForm({ ...stopForm, address: e.target.value })}
                />
</Field>

              {/* Stop Location Map */}
              <div>
                <label className="label">Location on Map</label>
                <p className="text-xs text-gray-400 mb-1">Click to set this stop's location</p>
                <LocationPickerMap
                  latitude={stopForm.latitude}
                  longitude={stopForm.longitude}
                  onChange={(lat, lng) => setStopForm({ ...stopForm, latitude: lat, longitude: lng })}
                  height="180px"
                />
                {stopForm.latitude && (
                  <p className="text-xs text-gray-500 mt-1">
                    {stopForm.latitude}, {stopForm.longitude}
                    <button
                      type="button"
                      onClick={() => setStopForm({ ...stopForm, latitude: null, longitude: null })}
                      className="ml-2 text-red-500 hover:text-red-700"
                    >
                      Clear
                    </button>
                  </p>
                )}
              </div>

              <Field label="Order">
<input
                  type="number"
                  min="1"
                  className="input"
                  placeholder="Stop order (1, 2, 3...)"
                  value={stopForm.stop_order}
                  onChange={(e) => setStopForm({ ...stopForm, stop_order: e.target.value })}
                />
</Field>

              <div className="grid grid-cols-2 gap-4">
                <Field label="Pickup Time" required>
<input
                    type="time"
                    className="input"
                    value={stopForm.pickup_time}
                    onChange={(e) => setStopForm({ ...stopForm, pickup_time: e.target.value })}
                  />
</Field>
                <Field label="Drop Time" required>
<input
                    type="time"
                    className="input"
                    value={stopForm.drop_time}
                    onChange={(e) => setStopForm({ ...stopForm, drop_time: e.target.value })}
                  />
</Field>
              </div>
            </div>

            {(createStopMutation.isError || updateStopMutation.isError) && (
              <div className="mt-4 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                {getErrorMessage(createStopMutation.error || updateStopMutation.error, 'Failed to save stop. Please try again.')}
              </div>
            )}

            <div className="flex justify-end space-x-3 mt-6">
              <button onClick={closeStopModal} className="btn btn-secondary">
                Cancel
              </button>
              <button
                onClick={handleStopSubmit}
                disabled={createStopMutation.isPending || updateStopMutation.isPending || !stopFormValid}
                className="btn btn-primary"
              >
                {(createStopMutation.isPending || updateStopMutation.isPending)
                  ? 'Saving...'
                  : editingStop ? 'Save Changes' : 'Add Stop'}
              </button>
            </div>
          </Modal>
      )}

      {/* Delete Stop Confirmation Modal */}
      {deleteStopConfirm && (
        <Modal open size="sm" closeOnBackdrop={false}>
          <h2 className="text-xl font-bold text-gray-900 mb-2">Delete Stop</h2>
          <p className="text-gray-600 mb-6">
            Are you sure you want to delete stop <strong>{deleteStopConfirm.name}</strong>?
            Students assigned to this stop will lose their transport assignment.
          </p>

          {deleteStopMutation.isError && (
            <div className="mb-4 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
              {getErrorMessage(deleteStopMutation.error, 'Failed to delete stop.')}
            </div>
          )}

          <div className="flex justify-end space-x-3">
            <button onClick={() => setDeleteStopConfirm(null)} className="btn btn-secondary">
              Cancel
            </button>
            <button
              onClick={() => deleteStopMutation.mutate(deleteStopConfirm.id)}
              disabled={deleteStopMutation.isPending}
              className="btn btn-danger"
            >
              {deleteStopMutation.isPending ? 'Deleting...' : 'Delete'}
            </button>
          </div>
        </Modal>
      )}

      {/* Delete Confirmation Modal */}
      {deleteConfirm && (
        <Modal open  size="sm" closeOnBackdrop={false}>
            <h2 className="text-xl font-bold text-gray-900 mb-2">Delete Route</h2>
            <p className="text-gray-600 mb-6">
              Are you sure you want to delete route <strong>{deleteConfirm.name}</strong>?
              This will also remove its stops and student assignments, and unlink any vehicles from it.
            </p>

            {deleteRouteMutation.isError && (
              <div className="mb-4 p-3 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                {getErrorMessage(deleteRouteMutation.error, 'Failed to delete route.')}
              </div>
            )}

            <div className="flex justify-end space-x-3">
              <button onClick={() => setDeleteConfirm(null)} className="btn btn-secondary">
                Cancel
              </button>
              <button
                onClick={() => deleteRouteMutation.mutate(deleteConfirm.id)}
                disabled={deleteRouteMutation.isPending}
                className="btn btn-danger"
              >
                {deleteRouteMutation.isPending ? 'Deleting...' : 'Delete'}
              </button>
            </div>
          </Modal>
      )}
    </div>
  )
}

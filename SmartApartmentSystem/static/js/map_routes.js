(function () {
  const mapElement = document.getElementById("roomfinder-map");
  if (!mapElement || typeof L === "undefined") return;

  const apartmentAddress = mapElement.dataset.location;
  const apartmentTitle = mapElement.dataset.title;
  const apartmentCity = mapElement.dataset.city;
  const mapFrame = mapElement.closest(".map-frame");
  const buttons = Array.from(document.querySelectorAll("[data-route-strategy]"));
  const statusElement = document.getElementById("route-map-status");
  const resultElement = document.getElementById("route-result");
  const summaryElement = document.getElementById("route-summary");
  const metricsElement = document.getElementById("route-metrics");
  const rankingElement = document.getElementById("route-ranking");
  const helpElement = document.getElementById("route-help-text");
  const destinationInput = document.getElementById("commute-destination");
  const currentLocationButton = document.getElementById("use-current-location");
  const modeInput = document.querySelector('[name="travel_mode"]');
  const strategies = {
    nearby: {
      algorithm: "BFS (Breadth-First Search)",
      label: "Nearby apartments",
      explanation: "BFS explores the graph one connection layer at a time and selects the first apartment it reaches.",
      color: "#2356d8",
    },
    alternatives: {
      algorithm: "DFS (Depth-First Search)",
      label: "Alternative route",
      explanation: "DFS follows a residential branch deeply before backtracking, then selects the first apartment reached.",
      color: "#d97706",
    },
    efficient: {
      algorithm: "A* Search",
      label: "Efficient route",
      explanation: "A* adds distance traveled so far g(n) to the straight-line distance heuristic h(n), prioritizing the nearest apartment.",
      color: "#198754",
    },
    lowest_cost: {
      algorithm: "UCS (Uniform Cost Search)",
      label: "Lowest-cost route",
      explanation: "UCS expands the lowest accumulated travel-cost-plus-monthly-rent option first.",
      color: "#7c3aed",
    },
  };
  const BELAGAVI_CITY_CENTER = { lat: 15.8497, lng: 74.4977 };
  const BELAGAVI_VIEWBOX = "74.45,15.92,74.58,15.80";
  const BELAGAVI_MAX_DISTANCE_KM = 15;
  // Approximate anchors keep unresolved Belagavi addresses in their named neighborhood.
  const BELAGAVI_NEIGHBORHOOD_FALLBACKS = {
    "Vadgaon": { lat: 15.8365276, lng: 74.5234742 },
    "Shivbasava Nagar": { lat: 15.878, lng: 74.516 },
    "Nehru Nagar": { lat: 15.8857256, lng: 74.5184398 },
    "Omkar Nagar": { lat: 15.8365276, lng: 74.5234742 },
    "Shree Nagar": { lat: 15.8790497, lng: 74.5264076 },
    "Ganeshpur": { lat: 15.8401641, lng: 74.5193062 },
  };
  const belagaviNeighborhoods = [
    { pattern: /\b(?:vadagaon|vadgaon)\b/i, name: "Vadgaon" },
    { pattern: /\bshivbasav(?:a)?\s*nagar\b/i, name: "Shivbasava Nagar" },
    { pattern: /\bnehru\s*nagar\b/i, name: "Nehru Nagar" },
    { pattern: /\bomkar\s*nagar\b/i, name: "Omkar Nagar" },
    { pattern: /\bshree\s*nagar\b|\bshreenagar\b/i, name: "Shree Nagar" },
    { pattern: /\bganeshpur\b/i, name: "Ganeshpur" },
  ];
  const map = L.map(mapElement).setView([20, 0], 2);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  mapFrame.classList.add("map-frame--interactive");

  const graphLayer = L.layerGroup().addTo(map);
  const exploredLayer = L.layerGroup().addTo(map);
  const routeLayer = L.layerGroup().addTo(map);
  const markerLayer = L.layerGroup().addTo(map);
  const geocodeCache = new Map();
  const pendingGeocodes = new Map();
  let apartmentData = [];
  let destinationMarker = null;
  let currentOrigin = null;
  let latestSearch = null;
  let debounceTimer = null;
  let lastGeocodeRequest = 0;
  let geocodingUnavailable = false;
  let destinationGeneration = 0;

  function setStatus(message) {
    if (statusElement) statusElement.textContent = message;
  }

  function cacheKey(address, viewbox) {
    return `smart-apartment-geocode:v2:${viewbox || "global"}:${address.trim().toLowerCase()}`;
  }

  function distanceKm(first, second) {
    const radians = (degrees) => (degrees * Math.PI) / 180;
    const latitude1 = radians(first.lat);
    const latitude2 = radians(second.lat);
    const latitudeDelta = latitude2 - latitude1;
    const longitudeDelta = radians(second.lng - first.lng);
    const value =
      Math.sin(latitudeDelta / 2) ** 2 +
      Math.cos(latitude1) * Math.cos(latitude2) * Math.sin(longitudeDelta / 2) ** 2;
    return 6371 * 2 * Math.asin(Math.sqrt(Math.max(0, Math.min(1, value))));
  }

  async function geocode(address, options = {}) {
    const text = (options.query || address).trim();
    const viewbox = options.viewbox || "";
    const key = cacheKey(text, viewbox);
    if (geocodeCache.has(key)) return geocodeCache.get(key);
    try {
      const saved = JSON.parse(localStorage.getItem(key));
      if (saved && Number.isFinite(saved.lat) && Number.isFinite(saved.lng)) {
        geocodeCache.set(key, saved);
        return saved;
      }
    } catch (error) {
      console.warn("The saved geocode cache could not be read.", error);
    }

    if (pendingGeocodes.has(key)) return pendingGeocodes.get(key);
    const request = fetchGeocode(text, options);
    pendingGeocodes.set(key, request);
    try {
      const position = await request;
      geocodeCache.set(key, position);
      try {
      localStorage.setItem(key, JSON.stringify(position));
      } catch (error) {
      console.warn("The geocode result could not be saved to local storage.", error);
      }
      return position;
    } finally {
      pendingGeocodes.delete(key);
    }
  }

  async function fetchGeocode(text, options) {
    if (geocodingUnavailable) {
      throw new Error("OpenStreetMap geocoding is unavailable.");
    }
    const viewbox = options.viewbox || "";
    const wait = Math.max(0, 1100 - (Date.now() - lastGeocodeRequest));
    if (wait) await new Promise((resolve) => window.setTimeout(resolve, wait));
    lastGeocodeRequest = Date.now();
    const url = new URL("https://nominatim.openstreetmap.org/search");
    url.searchParams.set("q", text);
    url.searchParams.set("format", "jsonv2");
    url.searchParams.set("limit", "5");
    if (viewbox) {
      url.searchParams.set("viewbox", viewbox);
      if (options.bounded) url.searchParams.set("bounded", "1");
    }
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 10000);
    let response;
    try {
      response = await fetch(url, { signal: controller.signal });
    } catch (error) {
      geocodingUnavailable = true;
      if (error.name === "AbortError") {
        throw new Error("OpenStreetMap geocoding timed out.");
      }
      throw new Error("OpenStreetMap geocoding is unavailable.");
    } finally {
      window.clearTimeout(timeoutId);
    }
    if (!response.ok) {
      if (response.status === 429 || response.status >= 500) geocodingUnavailable = true;
      throw new Error("OpenStreetMap could not geocode this location.");
    }
    const matches = await response.json();
    const match = matches.find((item) => {
      const position = { lat: Number(item.lat), lng: Number(item.lon) };
      const cityLevelResult = ["city", "administrative", "county", "state"].includes(
        item.type || item.addresstype,
      );
      return (
        Number.isFinite(position.lat) &&
        Number.isFinite(position.lng) &&
        (!options.belagaviOnly ||
          (distanceKm(BELAGAVI_CITY_CENTER, position) <= BELAGAVI_MAX_DISTANCE_KM &&
            (options.allowCity || !cityLevelResult)))
      );
    });
    if (!match) throw new Error(`No map location found for “${text}” in the requested area.`);
    return { lat: Number(match.lat), lng: Number(match.lon) };
  }

  function isBelagaviListing(apartment) {
    const city = String(apartment.city || "").trim().toLowerCase();
    return (
      ["belagavi", "belgavi", "belgaum"].includes(city) ||
      /\b(?:belagavi|belgavi|belgaum)\b/i.test(apartment.address || "")
    );
  }

  function neighborhoodQueries(apartment) {
    const text = `${apartment.address || ""} ${apartment.title || ""}`;
    return belagaviNeighborhoods
      .map((neighborhood) => ({
        name: neighborhood.name,
        position: text.search(neighborhood.pattern),
      }))
      .filter((neighborhood) => neighborhood.position >= 0)
      .sort((first, second) => first.position - second.position)
      .map((neighborhood) => neighborhood.name);
  }

  async function geocodeBelagavi(query, options = {}) {
    return geocode(query, {
      viewbox: BELAGAVI_VIEWBOX,
      belagaviOnly: true,
      allowCity: Boolean(options.allowCity),
    });
  }

  async function geocodeApartment(apartment) {
    if (!isBelagaviListing(apartment)) {
      try {
        return { ...(await geocode(apartment.address)), location_approximate: false };
      } catch (addressError) {
        if (!apartment.city) throw addressError;
        return {
          ...(await geocode(apartment.city)),
          location_approximate: true,
        };
      }
    }

    const qualifiedAddress =
      `${apartment.title}, ${apartment.address}, Belagavi, Karnataka, India`;
    try {
      return {
        ...(await geocodeBelagavi(qualifiedAddress)),
        location_approximate: false,
      };
    } catch (addressError) {
      let fallbackError = addressError;
      const neighborhoods = neighborhoodQueries(apartment);
      for (const neighborhood of neighborhoods) {
        try {
          return {
            ...(await geocodeBelagavi(`${neighborhood}, Belagavi, Karnataka, India`)),
            location_approximate: true,
          };
        } catch (error) {
          fallbackError = error;
          if (/geocoding (?:is unavailable|timed out)/i.test(error.message)) break;
        }
      }
      const neighborhoodFallback = neighborhoods
        .map((neighborhood) => BELAGAVI_NEIGHBORHOOD_FALLBACKS[neighborhood])
        .find(Boolean);
      if (neighborhoodFallback) {
        return { ...neighborhoodFallback, location_approximate: true };
      }
      if (geocodingUnavailable) {
        return { ...BELAGAVI_CITY_CENTER, location_approximate: true };
      }
      try {
        return {
          ...(await geocodeBelagavi("Belagavi, Karnataka, India", { allowCity: true })),
          location_approximate: true,
        };
      } catch (cityError) {
        throw new Error(
          `Could not locate ${apartment.title} in Belagavi. ${fallbackError.message} ${cityError.message}`,
        );
      }
    }
  }

  function point(location) {
    return [location.lat, location.lng];
  }

  function popupText(text) {
    const content = document.createElement("span");
    content.textContent = text;
    return content;
  }

  function clearSearchLayers() {
    graphLayer.clearLayers();
    exploredLayer.clearLayers();
    routeLayer.clearLayers();
    markerLayer.clearLayers();
    destinationMarker = null;
  }

  function drawLocationMarkers(origin, listings, path) {
    clearSearchLayers();
    destinationMarker = L.marker(point(origin), {
      title: origin.title,
    }).bindPopup(popupText(`Route starts here: ${origin.title}`));
    destinationMarker.addTo(markerLayer);

    listings.forEach((listing) => {
      L.circleMarker(point(listing), {
        radius: 6,
        color: "#2356d8",
        fillColor: "#2356d8",
        fillOpacity: 0.9,
      }).bindPopup(
        popupText(
          `${listing.title} · ₹${Number(listing.rent).toLocaleString("en-IN")}/month` +
            (listing.location_approximate ? " · approximate location" : ""),
        ),
      ).on("click", () => showApartmentLine(String(listing.id))).addTo(markerLayer);
    });

    const bounds = L.latLngBounds([point(origin), ...path.map(point)]);
    map.fitBounds(bounds, { padding: [24, 24], maxZoom: 14 });
  }

  function setDestination(address, position) {
    clearSearchLayers();
    currentOrigin = null;
    const location = { ...position, title: address.trim() };
    destinationMarker = L.marker(point(location), { title: location.title })
      .bindPopup(popupText(`Destination: ${location.title}`))
      .addTo(markerLayer);
    map.setView(point(location), 13);
    setStatus(`Located “${location.title}”. Choose a route search algorithm.`);
    return location;
  }

  async function resolveDestination(address) {
    destinationGeneration += 1;
    const position = await geocode(address);
    return setDestination(address, position);
  }

  function updateDestination() {
    const address = destinationInput.value.trim();
    const generation = ++destinationGeneration;
    currentOrigin = null;
    if (!address) {
      clearSearchLayers();
      setStatus("Enter a college or workplace to locate it on the map.");
      return;
    }
    clearTimeout(debounceTimer);
    debounceTimer = window.setTimeout(async () => {
      try {
        setStatus("Searching OpenStreetMap for the entered location…");
        const position = await geocode(address);
        if (generation !== destinationGeneration || destinationInput.value.trim() !== address) {
          return;
        }
        setDestination(address, position);
      } catch (error) {
        if (generation === destinationGeneration) setStatus(error.message);
      }
    }, 850);
  }

  function useCurrentLocation() {
    if (!navigator.geolocation) {
      setStatus("This browser does not support current-location access. Enter a location instead.");
      return;
    }
    clearTimeout(debounceTimer);
    destinationGeneration += 1;
    currentLocationButton.disabled = true;
    setStatus("Requesting permission to use your current location…");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        currentOrigin = {
          lat: position.coords.latitude,
          lng: position.coords.longitude,
          title: "My current location",
        };
        clearSearchLayers();
        destinationMarker = L.circleMarker(point(currentOrigin), {
          radius: 9,
          color: "#fff",
          weight: 3,
          fillColor: "#2356d8",
          fillOpacity: 1,
        })
          .bindPopup(popupText("Route starts here: My current location"))
          .addTo(markerLayer);
        map.setView(point(currentOrigin), 14);
        setStatus("Current location selected. The four searches will now find apartments from here.");
        currentLocationButton.disabled = false;
      },
      (error) => {
        const messages = {
          1: "Location permission was denied. Allow location access or enter a location instead.",
          2: "Your current location is unavailable. Try again or enter a location instead.",
          3: "The location request timed out. Try again or enter a location instead.",
        };
        setStatus(messages[error.code] || "Could not read your current location. Enter a location instead.");
        currentLocationButton.disabled = false;
      },
      { enableHighAccuracy: true, maximumAge: 30000, timeout: 15000 },
    );
  }

  function makeListItem(listing, index) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = `/apartment/${encodeURIComponent(listing.id)}`;
    link.textContent = `${index + 1}. ${listing.title} — ₹${Number(
      listing.rent,
    ).toLocaleString("en-IN")}/month`;
    item.appendChild(link);
    item.append(
      document.createTextNode(
        ` · ${listing.distance_km.toFixed(1)} km direct distance · estimated ₹${Number(
          listing.estimated_cost,
        ).toLocaleString("en-IN")}` +
          (listing.location_approximate ? " · approximate location" : ""),
      ),
    );
    const showRoute = document.createElement("button");
    showRoute.type = "button";
    showRoute.className = "btn btn-sm btn-link py-0";
    showRoute.dataset.routeApartment = String(listing.id);
    showRoute.textContent = "Show line";
    item.appendChild(showRoute);
    return item;
  }

  function displaySearch(data, strategy, origin, listings) {
    const selected = data.ranked_apartments[0];
    if (!selected) throw new Error("No mapped apartments were found for this destination.");
    latestSearch = { data, strategy, origin, listings };
    const routeNames = data.path.map((node) => node.title);
    const cost = Number(data.estimated_cost).toLocaleString("en-IN");
    summaryElement.textContent = `${strategy.algorithm} selected ${selected.title} (₹${Number(
      selected.rent,
    ).toLocaleString("en-IN")}/month)`;
    metricsElement.textContent =
      `Nodes visited: ${data.nodes_visited} · Total distance: ${data.distance_km.toFixed(
        2,
      )} km · Estimated cost: ₹${cost} · Execution time: ${data.execution_time_ms.toFixed(3)} ms`;
    helpElement.textContent =
      `${strategy.explanation} Selected route: ${routeNames.join(" → ")}. ` +
      `The displayed cost combines monthly rent and estimated one-way transport cost; fares and real road routes are not verified.`;
    rankingElement.replaceChildren(
      ...data.ranked_apartments.map(makeListItem),
    );
    resultElement.hidden = false;
  }

  function showApartmentLine(apartmentId) {
    if (!latestSearch) return;
    const listing = latestSearch.listings.find(
      (item) => String(item.id) === apartmentId,
    );
    const ranked = latestSearch.data.ranked_apartments.find(
      (item) => String(item.id) === apartmentId,
    );
    if (!listing || !ranked) return;

    routeLayer.clearLayers();
    L.polyline([point(latestSearch.origin), point(listing)], {
      color: latestSearch.strategy.color,
      opacity: 0.95,
      weight: 5,
      dashArray: "8 6",
    }).addTo(routeLayer);
    L.circleMarker(point(listing), {
      radius: 9,
      color: latestSearch.strategy.color,
      fillColor: "#fff",
      fillOpacity: 1,
      weight: 3,
    }).addTo(routeLayer);
    map.fitBounds([point(latestSearch.origin), point(listing)], {
      padding: [24, 24],
      maxZoom: 14,
    });
    summaryElement.textContent =
      `${latestSearch.strategy.algorithm} ranking · Direct line to ${listing.title}`;
    metricsElement.textContent =
      `Nodes visited: ${latestSearch.data.nodes_visited} · Total distance: ${ranked.distance_km.toFixed(
        2,
      )} km direct · Estimated cost: ₹${Number(ranked.estimated_cost).toLocaleString(
        "en-IN",
      )} · Execution time: ${latestSearch.data.execution_time_ms.toFixed(3)} ms`;
    helpElement.textContent =
      `${latestSearch.strategy.explanation} The dashed line shows the straight-line estimate from ` +
      `${latestSearch.origin.title} to ${listing.title}; it is not a road route.`;
    setStatus(`Showing a direct distance estimate to ${listing.title}.`);
  }

  function drawSearch(data, origin, listings, color) {
    drawLocationMarkers(origin, listings, data.path);
    const nodeById = new Map(data.nodes.map((node) => [String(node.id), node]));
    (data.edges || []).forEach((edge) => {
      const first = nodeById.get(String(edge.from));
      const second = nodeById.get(String(edge.to));
      if (!first || !second) return;
      L.polyline([point(first), point(second)], {
        color: "#9aa7b8",
        opacity: 0.35,
        weight: 1,
      }).addTo(graphLayer);
    });
    (data.explored_edges || []).forEach((edge) => {
      const first = nodeById.get(String(edge.from));
      const second = nodeById.get(String(edge.to));
      if (!first || !second) return;
      L.polyline([point(first), point(second)], {
        color: "#f0ad4e",
        opacity: 0.8,
        weight: 2,
        dashArray: "5 6",
      }).addTo(exploredLayer);
    });
    data.nodes.filter((node) => node.waypoint).forEach((node) => {
      L.circleMarker(point(node), {
        radius: 3,
        color: "#718096",
        fillColor: "#fff",
        fillOpacity: 1,
      }).addTo(markerLayer);
    });
    const route = [origin, ...data.path];
    L.polyline(route.map(point), {
      color,
      opacity: 0.95,
      weight: 5,
    }).addTo(routeLayer);
  }

  async function runSearch(button) {
    const strategy = strategies[button.dataset.routeStrategy];
    const address = destinationInput.value.trim();
    if (!currentOrigin && !address) {
      setStatus("Enter a college or workplace before choosing a route.");
      destinationInput.focus();
      return;
    }
    clearTimeout(debounceTimer);
    buttons.forEach((item) => {
      item.disabled = true;
      item.classList.toggle("route-option-selected", item === button);
      item.setAttribute("aria-pressed", String(item === button));
    });
    resultElement.hidden = true;
    setStatus("Resolving the destination and listing locations with OpenStreetMap…");
    try {
      const origin = currentOrigin || await resolveDestination(address);
      if (!apartmentData.length) {
        const response = await fetch("/api/apartments/graph-data");
        if (!response.ok) throw new Error("Apartment graph data could not be loaded.");
        const data = await response.json();
        apartmentData = data.apartments;
      }

      const listings = [];
      let failedGeocodes = 0;
      let approximateGeocodes = 0;
      for (let index = 0; index < apartmentData.length; index += 1) {
        const apartment = apartmentData[index];
        setStatus(`Resolving apartment locations (${index + 1}/${apartmentData.length})…`);
        try {
          const position = await geocodeApartment(apartment);
          listings.push({ ...apartment, ...position });
          if (position.location_approximate) approximateGeocodes += 1;
        } catch {
          if (!apartment.city) {
            failedGeocodes += 1;
            continue;
          }
          failedGeocodes += 1;
        }
      }
      if (!listings.length) {
        throw new Error("No apartment addresses could be located. Check listing addresses and try again.");
      }

      const response = await fetch("/api/apartments/graph-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin: { lat: origin.lat, lng: origin.lng, title: origin.title },
          locations: listings.map((listing) => ({
            id: listing.id,
            lat: listing.lat,
            lng: listing.lng,
            approximate: Boolean(listing.location_approximate),
          })),
          strategy: button.dataset.routeStrategy,
          travel_mode: modeInput.value,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "The graph search could not be completed.");
      drawSearch(data, origin, listings, strategy.color);
      displaySearch(data, strategy, origin, listings);
      setStatus(
        `Search complete. ${data.ranked_apartments.length} listings ranked; ` +
          `${approximateGeocodes} used approximate fallback locations; ` +
          `${failedGeocodes} could not be located. The graph includes generated nearby waypoints.`,
      );
    } catch (error) {
      setStatus(error.message || "The route search failed. Please try again.");
    } finally {
      buttons.forEach((item) => {
        item.disabled = false;
      });
    }
  }

  if (destinationInput && modeInput && statusElement) {
    destinationInput.addEventListener("input", updateDestination);
    destinationInput.addEventListener("change", updateDestination);
    if (currentLocationButton) {
      currentLocationButton.addEventListener("click", useCurrentLocation);
    }
    if (destinationInput.value.trim()) updateDestination();
    buttons.forEach((button) => {
      button.disabled = false;
      button.addEventListener("click", () => runSearch(button));
    });
    rankingElement.addEventListener("click", (event) => {
      const button = event.target.closest("[data-route-apartment]");
      if (button) showApartmentLine(button.dataset.routeApartment);
    });

    fetch("/api/apartments/graph-data")
      .then((response) => {
        if (!response.ok) throw new Error("Apartment listings could not be loaded.");
        return response.json();
      })
      .then((data) => {
        apartmentData = data.apartments;
        if (!destinationInput.value.trim()) {
          setStatus("Enter a college or workplace to locate it on the map.");
        }
      })
      .catch((error) => setStatus(error.message));
  }

  geocodeApartment({
    address: apartmentAddress,
    city: apartmentCity,
    title: apartmentTitle,
  })
    .then((position) => {
      if (currentOrigin || (destinationInput && destinationInput.value.trim())) return;
      map.setView(point(position), 14);
      L.marker(point(position), { title: apartmentTitle })
        .bindPopup(
          popupText(
            apartmentTitle +
              (position.location_approximate ? " · approximate location" : ""),
          ),
        )
        .addTo(markerLayer);
    })
    .catch((error) => setStatus(error.message));

  window.setTimeout(() => map.invalidateSize(), 0);
})();

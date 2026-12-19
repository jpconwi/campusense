import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Loading } from "../components/Ui.jsx";

function normalizeRoomDays(value, weekdayOptions) {
  const rangeMap = {
    "monday-friday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
    "monday-saturday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
    "monday-sunday": weekdayOptions,
    "saturday-sunday": ["Saturday", "Sunday"],
  };
  const rangeDays = rangeMap[String(value).trim().toLocaleLowerCase()];
  const tokens = rangeDays || String(value).split(",").map((day) => day.trim()).filter(Boolean);
  const dayMap = new Map(weekdayOptions.map((day) => [day.toLocaleLowerCase(), day]));
  const selected = tokens.map((day) => dayMap.get(day.toLocaleLowerCase()));
  if (selected.length && selected.every(Boolean)) return { selected: [...new Set(selected)], custom: "" };
  const knownDays = selected.filter(Boolean);
  const customDays = tokens.filter((day) => !dayMap.has(day.toLocaleLowerCase())).join(", ");
  return { selected: [...new Set([...knownDays, "Other"])], custom: customDays || String(value) };
}

function parseRoomTimes(value, customDays = "") {
  const entries = String(value || "").split(";").map((item) => item.trim()).filter(Boolean);
  const weekdaySet = new Set(["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]);
  const customDaySet = new Set(String(customDays).split(",").map((day) => day.trim().toLocaleLowerCase()).filter(Boolean));
  const parsed = entries.map((entry) => {
    const match = entry.match(/^([^:]+):\s*(.+)$/);
    if (!match) return null;
    const days = match[1].split(",").map((day) => day.trim());
    return days.length && days.every((day) => weekdaySet.has(day.toLocaleLowerCase()) || customDaySet.has(day.toLocaleLowerCase()))
      ? [days, match[2].trim()] : null;
  });
  if (!parsed.length || !parsed.every(Boolean)) return null;
  return Object.fromEntries(parsed.flatMap(([days, time]) => days.map((day) => [day, time])));
}

function isRestroom(values) {
  return /restroom|bathroom|washroom|comfort\s*room|\bcr\b|toilet/i.test(String(values.room_type || ""));
}

function EquipmentSelect({ options, value, onChange }) {
  const [open, setOpen] = useState(false);
  const selected = String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
  const equipmentOptions = [...new Set([
    ...(options || []),
    ...selected.filter((item) => !(options || []).includes(item)),
  ])];

  function toggle(option, checked) {
    const next = checked
      ? option === "None" ? [option] : [...selected.filter((item) => item !== "None"), option]
      : selected.filter((item) => item !== option);
    onChange(next.join(", "));
  }

  return (
    <div className="equipment-select">
      <button className="equipment-select-trigger" type="button" aria-label="Select equipment"
        aria-expanded={open} onClick={() => setOpen((current) => !current)}>
        <span>{selected.length ? selected.join(", ") : "Choose equipment..."}</span>
        <span className="equipment-select-chevron" aria-hidden="true" />
      </button>
      {open && <div className="equipment-select-menu" role="group" aria-label="Available equipment">
        {equipmentOptions.map((option) => (
          <label className="equipment-option" key={option}>
            <input type="checkbox" checked={selected.includes(option)}
              onChange={(event) => toggle(option, event.target.checked)} />
            {option}
          </label>
        ))}
      </div>}
    </div>
  );
}

/** Rooms, Campus Information and Announcements: add a row, list rows, delete a row. */
export default function AdminDataset({ kind, tabs, onSelectTab }) { // kind = "rooms" | "campus" | "announcements"
  const { setFlash } = useAuth();
  const [data, setData] = useState(null);
  const [values, setValues] = useState({});
  const [editing, setEditing] = useState(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [announcementDetails, setAnnouncementDetails] = useState(null);
  const [announcementPeriod, setAnnouncementPeriod] = useState("all");
  const [search, setSearch] = useState("");
  const [roomFilter, setRoomFilter] = useState("");
  const [page, setPage] = useState(1);

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (kind === "rooms") {
      params.set("page", String(page)); params.set("page_size", "100");
      if (search.trim()) params.set("search", search.trim());
      if (roomFilter.startsWith("department:")) params.set("department", roomFilter.slice("department:".length));
      if (roomFilter.startsWith("building:")) params.set("building", roomFilter.slice("building:".length));
    }
    const query = params.toString();
    const suffix = query ? `?${query}` : "";
    api(`/api/admin/${kind}${suffix}`).then(setData).catch(() => {});
  }, [kind, page, search, roomFilter]);
  useEffect(() => { setData(null); setValues({}); setEditing(null); setEditorOpen(false); setSearch(""); setRoomFilter(""); setPage(1); }, [kind]);
  useEffect(() => { const timer = setTimeout(load, kind === "rooms" ? 250 : 0); return () => clearTimeout(timer); }, [load, kind]);
  useEffect(() => {
    if (data) document.title = `${tabs ? "Campus Data" : data.title} | NEMSU`;
  }, [data, tabs]);

  async function save(e) {
    e.preventDefault();
    if (kind === "rooms" && values.status === "Available" && !isRestroom(values)) {
      const selectedDays = String(values.available_days || "").split(",").map((day) => day.trim()).filter(Boolean);
      const customDays = String(values.available_days_custom || "").trim();
      const dayKeys = selectedDays.filter((day) => day !== "Other");
      if (selectedDays.includes("Other")) dayKeys.push("Other");
      const missingTime = dayKeys.some((day) => {
        const time = values[`available_time_${day}`];
        return !time || (time === "Other" && !String(values[`available_time_custom_${day}`] || "").trim());
      });
      if (!selectedDays.length || (selectedDays.includes("Other") && !customDays) || missingTime) {
        setFlash({ text: "Choose the available days and set a time for each day.", kind: "error" });
        return;
      }
    }
    try {
      const payload = { ...values };
      const restroomAlwaysOpen = kind === "rooms" && payload.status === "Available" && isRestroom(payload);
      const selectedDays = String(payload.available_days || "").split(",").map((day) => day.trim()).filter(Boolean);
      const customDays = String(payload.available_days_custom || "").trim();
      const dayKeys = selectedDays.filter((day) => day !== "Other");
      if (selectedDays.includes("Other")) dayKeys.push("Other");
      payload.available_days = restroomAlwaysOpen ? "Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday" : [...selectedDays.filter((day) => day !== "Other"),
        ...(selectedDays.includes("Other") && customDays ? [customDays] : [])].join(", ");
      payload.available_time = restroomAlwaysOpen ? "All day" : dayKeys.map((day) => {
        const label = day === "Other" ? customDays : day;
        const selectedTime = payload[`available_time_${day}`];
        const time = selectedTime === "Other"
          ? String(payload[`available_time_custom_${day}`] || "").trim() : selectedTime;
        return `${label}: ${time}`;
      }).join("; ");
      for (const key of Object.keys(payload)) {
        if (key === "available_days_custom" || key.startsWith("available_time_")) delete payload[key];
      }
      const r = await api(editing ? `/api/admin/${kind}/${editing.id}` : `/api/admin/${kind}`, {
        method: editing ? "PUT" : "POST", json: payload,
      });
      setFlash({ text: r.message, kind: "info" });
      setValues({});
      setEditing(null);
      if (tabs && ["rooms", "campus"].includes(kind)) setEditorOpen(false);
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    load();
  }

  async function importRooms(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const form = new FormData(); form.append("file", file);
    try {
      const result = await api("/api/admin/rooms/import", { method: "POST", form });
      setFlash({ text: result.message, kind: "info" });
      if (page === 1) load(); else setPage(1);
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    event.target.value = "";
  }

  function edit(row) {
    setEditing(row);
    const floorOptions = fields.find(([name]) => name === "floor")?.[4] || [];
    const existingFloor = String(row.floor ?? "").trim().toLocaleLowerCase();
    const floor = floorOptions.find((option) => option.toLocaleLowerCase() === existingFloor) || "";
    const weekdayOptions = (fields.find(([name]) => name === "available_days")?.[4] || [])
      .filter((option) => option !== "Other");
    const existingDays = normalizeRoomDays(row.available_days, weekdayOptions);
    const timeOptions = fields.find(([name]) => name === "available_time")?.[4] || [];
    const parsedTimes = parseRoomTimes(row.available_time, existingDays.custom);
    setValues(Object.fromEntries(fields.filter(([name]) => name !== "room_id")
      .flatMap(([name, , , type, options]) => {
        const existing = row[name] ?? "";
        if (name === "available_days" && existing && type === "multiselect") {
          return [[name, existingDays.selected.join(", ")],
            ...(existingDays.selected.includes("Other") ? [[`${name}_custom`, existingDays.custom]] : [])];
        }
        if (name === "available_time" && existing) {
          const dayKeys = existingDays.selected.filter((day) => day !== "Other");
          if (existingDays.selected.includes("Other")) dayKeys.push("Other");
          return dayKeys.flatMap((day) => {
            const saved = parsedTimes
              ? parsedTimes[day] || (day === "Other" ? parsedTimes[existingDays.custom] : "")
              : existing;
            if (!saved) return [];
            if (timeOptions.includes(saved)) return [[`available_time_${day}`, saved]];
            return [[`available_time_${day}`, "Other"], [`available_time_custom_${day}`, saved]];
          });
        }
        if (["available_days", "available_time"].includes(name) && existing
            && type === "select" && !options.includes(existing)) {
          return [[name, "Other"], [`${name}_custom`, existing]];
        }
        return [[name, name === "floor" ? floor : existing]];
      })));
    setEditorOpen(true);
  }

  function openAdd() {
    setEditing(null);
    setValues({});
    setEditorOpen(true);
  }

  const closeEditor = useCallback(() => {
    setEditorOpen(false);
    setEditing(null);
    setValues({});
  }, []);

  useEffect(() => {
    if (!editorOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") closeEditor();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [editorOpen, closeEditor]);

  async function remove(row) {
    if (!window.confirm(kind === "announcements" ? "Delete this announcement?" : "Delete this row?")) return false;
    try {
      const r = await api(`/api/admin/${kind}/${row.id}`, { method: "DELETE" });
      setFlash({ text: r.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); return false; }
    load();
    return true;
  }

  const title = data?.title || "";
  const fields = data?.fields || [];
  const rows = data?.rows || [];
  const empty = data?.empty || "No entries yet.";
  const searchable = kind === "rooms" || kind === "campus" || kind === "announcements";
  const modalEditor = Boolean(tabs) && (kind === "rooms" || kind === "campus");
  const visibleRows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const periodDays = { day: 1, week: 7, month: 30 }[announcementPeriod];
    const periodStart = periodDays ? new Date() : null;
    if (periodStart) {
      periodStart.setHours(0, 0, 0, 0);
      periodStart.setDate(periodStart.getDate() - (periodDays - 1));
    }
    return rows.filter((row) => {
      const matchesSearch = !query || fields.some(([field]) =>
        String(row[field] ?? "").toLocaleLowerCase().includes(query));
      if (!matchesSearch) return false;
      if (kind !== "announcements" || !periodStart) return true;
      const postedAt = Date.parse(row.created_at || "");
      return Number.isFinite(postedAt) && postedAt >= periodStart.getTime();
    });
  }, [rows, fields, search, announcementPeriod, kind]);

  function renderEditorFields() {
    const restroom = kind === "rooms" && isRestroom(values);
    return <div className="admin-dataset-form-grid">
      {restroom && values.status === "Available" && <p className="muted" style={{ gridColumn: "1 / -1", margin: 0 }}>
        Restrooms are available every day, all day.
      </p>}
      {fields.filter(([name]) => name !== "room_id"
        && (!["available_days", "available_time"].includes(name) || (values.status === "Available" && !isRestroom(values))))
        .map(([name, label, required, type, options, placeholder]) => {
          const scheduleRequired = values.status === "Available"
            && ["available_days", "available_time"].includes(name);
          const selectedDays = String(values.available_days || "").split(",").map((day) => day.trim()).filter(Boolean);
          const timeDayKeys = selectedDays.filter((day) => day !== "Other");
          if (selectedDays.includes("Other")) timeDayKeys.push("Other");
          const set = (event) => setValues((current) => ({
            ...current,
            [name]: event.target.value,
            ...(name === "status" && event.target.value !== "Available"
              ? { available_days: "", available_days_custom: "",
                ...Object.fromEntries(Object.keys(current).filter((key) => key.startsWith("available_time_"))
                  .map((key) => [key, ""])) } : {}),
          }));
          const selectOptions = type === "select" ? [...new Map((options || []).map((option) => {
            const normalized = typeof option === "string"
              ? { value: option, label: option } : option;
            return [normalized.value, normalized];
          })).values()] : [];
          if (type === "select" && name !== "floor" && values[name]
              && !selectOptions.some((option) => option.value === values[name])) {
            selectOptions.push({ value: values[name], label: values[name] });
          }
          return (
            <div key={name} style={type === "textarea" || type === "multiselect" ? { gridColumn: "1 / -1" } : undefined}>
              {name === "available_time" ? <>
                <label>{label}{scheduleRequired ? " *" : ""}</label>
                {timeDayKeys.length ? timeDayKeys.map((day) => {
                  const dayLabel = day === "Other" ? values.available_days_custom || "Other days" : day;
                  const timeKey = `available_time_${day}`;
                  return <div key={day} className="room-day-time-row">
                    <label>{dayLabel}</label>
                    <select required={scheduleRequired} aria-label={`Available time for ${dayLabel}`}
                      value={values[timeKey] || ""}
                      onChange={(event) => setValues((current) => ({ ...current, [timeKey]: event.target.value }))}>
                      <option value="">Choose a time...</option>
                      {selectOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                    </select>
                    {values[timeKey] === "Other" && <input type="text" required={scheduleRequired}
                      aria-label={`Custom available time for ${dayLabel}`} placeholder="e.g. 10:00 AM-2:00 PM"
                      value={values[`available_time_custom_${day}`] || ""}
                      onChange={(event) => setValues((current) => ({ ...current, [`available_time_custom_${day}`]: event.target.value }))} />}
                  </div>;
                }) : <p className="muted">Select available days to set a time for each day.</p>}
              </> : <>
              <label>{label}{required || scheduleRequired ? " *" : ""}</label>
              {type === "textarea" ? (
                <textarea rows={4} required={required || scheduleRequired} value={values[name] || ""} onChange={set} />
              ) : type === "select" ? (
                <>
                  <select required={required || scheduleRequired} value={values[name] || ""} onChange={set}>
                    <option value="">Choose...</option>
                    {selectOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                  {name === "available_days" && values[name] === "Other" &&
                    <input type="text" required={scheduleRequired} aria-label={`Custom ${label.toLowerCase()}`}
                      placeholder="e.g. Monday, Wednesday, Friday"
                      value={values[`${name}_custom`] || ""}
                      onChange={(event) => setValues((current) => ({ ...current, [`${name}_custom`]: event.target.value }))} />}
                </>
              ) : type === "multiselect" ? (
                name === "equipment" ? (
                  <EquipmentSelect options={options} value={values[name]}
                    onChange={(next) => setValues((current) => ({ ...current, [name]: next }))} />
                ) : <div className="equipment-options">
                  {[...new Set([...(options || []), ...String(values[name] || "").split(",").map((item) => item.trim()).filter((item) => item && !(options || []).includes(item))])].map((option) => {
                    const selected = String(values[name] || "").split(",").map((item) => item.trim()).filter(Boolean);
                    return <label className="equipment-option" key={option}>
                      <input type="checkbox" checked={selected.includes(option)} onChange={(event) => {
                        const next = event.target.checked
                          ? option === "None" ? [option] : [...selected.filter((item) => item !== "None"), option]
                          : selected.filter((item) => item !== option);
                        setValues((current) => ({ ...current, [name]: next.join(", ") }));
                      }} />{option}
                    </label>;
                  })}
                  {name === "available_days" && String(values[name] || "").split(",").map((day) => day.trim()).includes("Other") &&
                    <input type="text" required={scheduleRequired} style={{ gridColumn: "1 / -1" }} aria-label="Custom days available"
                      placeholder="e.g. Monday, Wednesday, Friday"
                      value={values.available_days_custom || ""}
                      onChange={(event) => setValues((current) => ({ ...current, available_days_custom: event.target.value }))} />}
                </div>
              ) : (
                <input type={type === "date" ? "date" : "text"} required={required || scheduleRequired}
                  placeholder={placeholder || ""} value={values[name] || ""} onChange={set} />
              )}
              </>}
            </div>
          );
        })}
    </div>;
  }

  if (!data) return <Loading label="Loading..." wide={1300} />;
  // announcements carry a computed Active / Scheduled / Expired status (rooms already have their own field)
  const extraStatus = rows.length > 0 && rows[0].status !== undefined && !fields.some(([n]) => n === "status");

  return (
    <div className="page admin-dataset-page">
      <h2 className="page-title">{tabs ? "Campus Data" : title}</h2>
      {tabs && <div className="filters" role="tablist" aria-label="Campus data sections">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={kind === key}
            className={kind === key ? "on" : ""} onClick={() => onSelectTab(key)}>
            {label}
          </button>
        ))}
      </div>}
      <div className="card">
        {modalEditor ? <div className="dataset-editor-launch">
          <div>
            <h3>{kind === "rooms" ? "Room management" : "Campus information"}</h3>
            {kind === "rooms" && <p className="muted">Room IDs are assigned sequentially when you add a room.</p>}
          </div>
          <div className="dataset-editor-actions">
            <button className="btn" type="button" onClick={openAdd}>
              {kind === "rooms" ? "Add room" : "Add campus information"}
            </button>
          </div>
        </div> : <>
        <h3>{editing ? "Edit room" : "Add"}</h3>
        {kind === "rooms" && <p className="muted">Room IDs are assigned sequentially when you add a room.</p>}
        <form className="inline-form" style={{ width: "100%" }} onSubmit={save}>
          <div className="admin-dataset-form-grid">
            {fields.filter(([name]) => name !== "room_id"
              && (!["available_days", "available_time"].includes(name) || (values.status === "Available" && !isRestroom(values))))
              .map(([name, label, required, type, options, placeholder]) => {
              const scheduleRequired = values.status === "Available"
                && ["available_days", "available_time"].includes(name);
              const set = (e) => setValues((v) => ({
                ...v,
                [name]: e.target.value,
                ...(name === "status" && e.target.value !== "Available"
                  ? { available_days: "", available_time: "" } : {}),
              }));
              const selectOptions = type === "select" ? [...new Map((options || []).map((option) => {
                const normalized = typeof option === "string"
                  ? { value: option, label: option } : option;
                return [normalized.value, normalized];
              })).values()] : [];
              if (type === "select" && values[name]
                  && !selectOptions.some((option) => option.value === values[name])) {
                selectOptions.push({ value: values[name], label: values[name] });
              }
              return (
                <div key={name} style={type === "textarea" || type === "multiselect" ? { gridColumn: "1 / -1" } : undefined}>
                  <label>{label}{required || scheduleRequired ? " *" : ""}</label>
                  {type === "textarea" ? (
                    <textarea rows={4} required={required || scheduleRequired} value={values[name] || ""} onChange={set} />
                  ) : type === "select" ? (
                    <select required={required || scheduleRequired} value={values[name] || ""} onChange={set}>
                      <option value="">Choose...</option>
                      {selectOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                    </select>
                  ) : type === "multiselect" ? (
                    name === "equipment" ? (
                      <EquipmentSelect options={options} value={values[name]}
                        onChange={(next) => setValues((current) => ({ ...current, [name]: next }))} />
                    ) : <div className="equipment-options">
                      {[...new Set([...(options || []), ...String(values[name] || "").split(",").map((item) => item.trim()).filter((item) => item && !(options || []).includes(item))])].map((option) => {
                        const selected = String(values[name] || "").split(",").map((item) => item.trim()).filter(Boolean);
                        return <label className="equipment-option" key={option}>
                          <input type="checkbox" checked={selected.includes(option)} onChange={(event) => {
                            const next = event.target.checked
                              ? option === "None" ? [option] : [...selected.filter((item) => item !== "None"), option]
                              : selected.filter((item) => item !== option);
                            setValues((v) => ({ ...v, [name]: next.join(", ") }));
                          }} />{option}
                        </label>;
                      })}
                    </div>
                  ) : (
                    <input type={type === "date" ? "date" : "text"} required={required || scheduleRequired}
                           placeholder={placeholder || ""} value={values[name] || ""} onChange={set} />
                  )}
                </div>
              );
            })}
          </div>
          <button className="btn" style={{ marginTop: 14 }} type="submit">{editing ? "Save changes" : "Add"}</button>
          {editing && <button className="btn secondary" style={{ margin: "14px 0 0 8px" }} type="button" onClick={() => { setEditing(null); setValues({}); }}>Cancel</button>}
        </form>
        </>}
      </div>

      {modalEditor && editorOpen && <div className="system-modal-backdrop" onMouseDown={(event) => {
        if (event.target === event.currentTarget) closeEditor();
      }}>
        <section className="system-modal dataset-editor-modal" role="dialog" aria-modal="true"
          aria-labelledby="dataset-editor-title" onMouseDown={(event) => event.stopPropagation()}>
          <div className="dataset-editor-modal-heading">
            <h3 id="dataset-editor-title">{editing
              ? `Edit ${kind === "rooms" ? "room" : "campus information"}`
              : `Add ${kind === "rooms" ? "room" : "campus information"}`}</h3>
            <button className="report-dialog-close" type="button" aria-label="Close form" onClick={closeEditor}>{"\u00d7"}</button>
          </div>
          {kind === "rooms" && <p className="muted">Room IDs are assigned sequentially when you add a room.</p>}
          <form className="inline-form dataset-editor-form" onSubmit={save}>
            {renderEditorFields()}
            {kind === "rooms" && !editing && <div className="dataset-toolbar dataset-editor-import-tools">
              <label>Import rooms from CSV <input type="file" accept=".csv,text/csv" onChange={importRooms} /></label>
            </div>}
            <div className="system-modal-actions">
              <button className="btn ghost" type="button" onClick={closeEditor}>Cancel</button>
              <button className="btn" type="submit">{editing ? "Save changes" : "Add"}</button>
            </div>
          </form>
        </section>
      </div>}

      {searchable && (
        <section className="card dataset-list-card">
          <div className="dataset-list-heading">
            <div>
              <h3>{kind === "rooms" ? "Room directory" : kind === "announcements" ? "Posted announcements" : "Campus knowledge"}</h3>
              <p>{kind === "rooms"
                ? "Find a room by name, room ID, building, or floor. Select a row to edit it."
                : kind === "announcements" ? "Review announcement details and current status."
                  : "Search campus topics, keywords, and answers."}</p>
            </div>
            <span className="dataset-count">{kind === "rooms" ? data.pagination?.total ?? rows.length : kind === "campus" ? rows.length : `${visibleRows.length} of ${rows.length}`}</span>
          </div>
          <div className={`dataset-toolbar${kind === "rooms" ? " dataset-room-filters" : kind === "announcements" ? " dataset-announcement-filters" : ""}`}>
            {kind === "rooms" && <label className="dataset-department-filter">
              <span className="sr-only">Filter rooms by department or building</span>
              <select value={roomFilter} onChange={(event) => { setRoomFilter(event.target.value); setPage(1); }}>
                <option value="">All departments and buildings</option>
                <optgroup label="Departments">
                  {(data.department_options || []).map((option) => (
                    <option key={`department:${option.value}`} value={`department:${option.value}`}>{option.label}</option>
                  ))}
                </optgroup>
                <optgroup label="Buildings">
                  {(data.building_options || []).map((option) => (
                    <option key={`building:${option.value}`} value={`building:${option.value}`}>{option.label}</option>
                  ))}
                </optgroup>
              </select>
            </label>}
            <label className="dataset-search">
              <span className="sr-only">{kind === "rooms" ? "Search rooms" : kind === "announcements" ? "Search announcements" : "Search campus information"}</span>
              <input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }}
                placeholder={kind === "rooms" ? "Search room name or ID..." : kind === "announcements" ? "Search announcements..." : "Search topics, keywords, or answers..."} />
            </label>
            {kind === "announcements" && <label className="dataset-announcement-period">
              <span>Posted</span>
              <select value={announcementPeriod} onChange={(event) => setAnnouncementPeriod(event.target.value)}>
                <option value="all">All time</option><option value="day">Day</option>
                <option value="week">Week</option><option value="month">Month</option>
              </select>
            </label>}
            {(search || roomFilter || (kind === "announcements" && announcementPeriod !== "all")) && <button className="btn secondary dataset-clear" type="button"
              onClick={() => { setSearch(""); setRoomFilter(""); setAnnouncementPeriod("all"); setPage(1); }}>Clear filters</button>}
          </div>
          {rows.length === 0 ? <p className="empty">{kind === "rooms" && (search || roomFilter)
            ? "No rooms match these filters." : empty}</p>
            : visibleRows.length === 0 ? <p className="empty">No entries match this search.</p>
              : kind === "rooms" ? <div className="admin-room-grid">
                {visibleRows.map((r) => (
                  <article className="admin-room-card" key={r.id}>
                    <div className="admin-room-card-header">
                      <div>
                        <h4>{r.name || "Unnamed room"}</h4>
                        <p>{[r.building, r.floor].filter(Boolean).join(" · ") || "Location not specified"}</p>
                        {r.room_id && <small>ID: {r.room_id}</small>}
                      </div>
                      <div className="dataset-actions">
                        <button className="btn small" type="button" onClick={() => edit(r)}>Edit</button>
                        <button className="btn small danger" type="button" onClick={() => remove(r)}>Delete</button>
                      </div>
                    </div>
                    <dl className="admin-room-details">
                      {fields.filter(([name]) => !["room_id", "name", "building", "floor"].includes(name))
                        .map(([name, label]) => (
                          <div className={name === "equipment" ? "admin-room-detail-equipment" : ""} key={name}>
                            <dt>{label.split(" (")[0]}</dt>
                            <dd>{r[name] || "Not set"}</dd>
                          </div>
                        ))}
                    </dl>
                  </article>
                ))}
              </div> : kind === "announcements" ? <div className="announcement-list">
                {visibleRows.map((r) => (
                  <article className="announcement-admin-card" key={r.id}>
                    <div className="announcement-admin-heading">
                      <div className="announcement-admin-title">
                        <h3>{r.title || "Untitled announcement"}</h3>
                        <span className="announcement-admin-category">{r.category || "Announcement"}</span>
                      </div>
                      <span className={`announcement-admin-status status-${String(r.status || "unknown").toLowerCase()}`}>
                        {r.status || "Status unavailable"}
                      </span>
                    </div>
                    <div className="announcement-admin-actions">
                      <button className="btn small secondary" type="button" onClick={() => setAnnouncementDetails(r)}>See details</button>
                    </div>
                  </article>
                ))}
              </div> : <div className="table-wrap"><table>
                <thead><tr>{fields.map(([name, label]) => <th key={name}>{label.split(" (")[0]}</th>)}{kind === "announcements" && <th>Posted by</th>}{extraStatus && <th>Status</th>}<th>Actions</th></tr></thead>
                <tbody>
                  {visibleRows.map((r) => (
                    <tr key={r.id}>
                      {fields.map(([name]) => <td key={name} className="desc">{r[name] || "-"}</td>)}
                      {kind === "announcements" && <td>{r.created_by_name || "Administration"} ({r.created_by_role === "super_admin" ? "Super Admin" : "Admin"})</td>}
                      {extraStatus && <td>{r.status}</td>}
                      <td className="dataset-actions">{kind === "rooms" && <button className="btn small" type="button" onClick={() => edit(r)}>Edit</button>} <button className="btn small danger" type="button" onClick={() => remove(r)}>Delete</button></td>
                    </tr>
                  ))}
                </tbody>
              </table></div>}
          {kind === "rooms" && data.pagination?.total > 0 && <div className="dataset-toolbar" aria-label="Room pages">
            <span className="muted">Page {page} of {data.pagination.pages}</span>
            <div><button className="btn secondary" type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button>{" "}
              <button className="btn secondary" type="button" disabled={page >= data.pagination.pages} onClick={() => setPage((value) => value + 1)}>Next</button></div>
          </div>}
        </section>
      )}

      {announcementDetails && <div className="system-modal-backdrop" onMouseDown={(event) => {
        if (event.target === event.currentTarget) setAnnouncementDetails(null);
      }}>
        <section className="system-modal announcement-details-modal" role="dialog" aria-modal="true"
          aria-labelledby="announcement-details-title" onMouseDown={(event) => event.stopPropagation()}>
          <div className="dataset-editor-modal-heading">
            <h3 id="announcement-details-title">{announcementDetails.title || "Announcement details"}</h3>
            <button className="report-dialog-close" type="button" aria-label="Close details" onClick={() => setAnnouncementDetails(null)}>{"\u00d7"}</button>
          </div>
          <div className="announcement-details-badges">
            <span className="announcement-admin-category">{announcementDetails.category || "Announcement"}</span>
            <span className={`announcement-admin-status status-${String(announcementDetails.status || "unknown").toLowerCase()}`}>
              {announcementDetails.status || "Status unavailable"}
            </span>
          </div>
          <p className="announcement-details-message">{announcementDetails.body || "No message provided."}</p>
          <div className="announcement-admin-meta">
            <span><b>Show from</b>{announcementDetails.start_date || "No start date"}</span>
            <span><b>Show until</b>{announcementDetails.end_date || "No end date"}</span>
            <span><b>Posted by</b>{announcementDetails.created_by_name || "Administration"} ({announcementDetails.created_by_role === "super_admin" ? "Super Admin" : "Admin"})</span>
          </div>
          <div className="system-modal-actions">
            <button className="btn small danger" type="button" onClick={async () => {
              if (await remove(announcementDetails)) setAnnouncementDetails(null);
            }}>Delete announcement</button>
            <button className="btn" type="button" onClick={() => setAnnouncementDetails(null)}>Close</button>
          </div>
        </section>
      </div>}

      {!searchable && rows.length ? (
        <div className="table-wrap"><table>
          <thead><tr>{fields.map(([name, label]) => <th key={name}>{label.split(" (")[0]}</th>)}{kind === "announcements" && <th>Posted by</th>}{extraStatus && <th>Status</th>}<th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                {fields.map(([name]) => <td key={name} className="desc">{r[name]}</td>)}
                {kind === "announcements" && <td>{r.created_by_name || "Administration"} ({r.created_by_role === "super_admin" ? "Super Admin" : "Admin"})</td>}
                {extraStatus && <td>{r.status}</td>}
                <td>{kind === "rooms" && <button className="btn small" type="button" onClick={() => edit(r)}>Edit</button>} <button className="btn small danger" type="button" onClick={() => remove(r)}>Delete</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : !searchable && <p className="empty">{empty}</p>}
    </div>
  );
}

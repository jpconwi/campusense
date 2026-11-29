import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Loading } from "../components/Ui.jsx";

/** Rooms, Campus Information and Announcements: add a row, list rows, delete a row. */
export default function AdminDataset({ kind, tabs, onSelectTab }) { // kind = "rooms" | "campus" | "announcements"
  const { setFlash } = useAuth();
  const [data, setData] = useState(null);
  const [values, setValues] = useState({});
  const [editing, setEditing] = useState(null);
  const [editorOpen, setEditorOpen] = useState(false);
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
    if (kind === "rooms" && values.status === "Available") {
      const selectedDays = String(values.available_days || "").split(",").map((day) => day.trim()).filter(Boolean);
      if (!selectedDays.length || (selectedDays.includes("Other") && !String(values.available_days_custom || "").trim())) {
        setFlash({ text: "Choose at least one available day.", kind: "error" });
        return;
      }
    }
    try {
      const payload = { ...values };
      const selectedDays = String(payload.available_days || "").split(",").map((day) => day.trim()).filter(Boolean);
      if (selectedDays.includes("Other")) {
        const customDays = String(payload.available_days_custom || "").trim();
        payload.available_days = [...selectedDays.filter((day) => day !== "Other"), customDays].filter(Boolean).join(", ");
      }
      for (const name of ["available_days", "available_time"]) {
        if (name === "available_time" && payload[name] === "Other") {
          payload[name] = String(payload[`${name}_custom`] || "").trim();
        }
        delete payload[`${name}_custom`];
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
    setValues(Object.fromEntries(fields.filter(([name]) => name !== "room_id")
      .flatMap(([name, , , type, options]) => {
        const existing = row[name] ?? "";
        if (name === "available_days" && existing && type === "multiselect") {
          const weekdayNames = options.filter((option) => option !== "Other");
          const weekdayMap = new Map(weekdayNames.map((day) => [day.toLocaleLowerCase(), day]));
          const rangeMap = {
            "monday-friday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            "monday-saturday": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
            "monday-sunday": weekdayNames,
            "saturday-sunday": ["Saturday", "Sunday"],
          };
          const rangeDays = rangeMap[String(existing).trim().toLocaleLowerCase()];
          const tokens = rangeDays || String(existing).split(",").map((day) => day.trim());
          const selected = tokens.map((day) => weekdayMap.get(day.toLocaleLowerCase()));
          if (selected.length && selected.every(Boolean)) return [[name, [...new Set(selected)].join(", ")]];
          return [[name, "Other"], [`${name}_custom`, existing]];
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
    if (!window.confirm("Delete this row?")) return;
    try {
      const r = await api(`/api/admin/${kind}/${row.id}`, { method: "DELETE" });
      setFlash({ text: r.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    load();
  }

  const title = data?.title || "";
  const fields = data?.fields || [];
  const rows = data?.rows || [];
  const empty = data?.empty || "No entries yet.";
  const searchable = kind === "rooms" || kind === "campus";
  const modalEditor = Boolean(tabs) && (kind === "rooms" || kind === "campus");
  const visibleRows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return rows.filter((row) => !query || fields.some(([field]) =>
      String(row[field] ?? "").toLocaleLowerCase().includes(query)));
  }, [rows, fields, search]);

  function renderEditorFields() {
    return <div className="admin-dataset-form-grid">
      {fields.filter(([name]) => name !== "room_id"
        && (!["available_days", "available_time"].includes(name) || values.status === "Available"))
        .map(([name, label, required, type, options, placeholder]) => {
          const scheduleRequired = values.status === "Available"
            && ["available_days", "available_time"].includes(name);
          const set = (event) => setValues((current) => ({
            ...current,
            [name]: event.target.value,
            ...(name === "status" && event.target.value !== "Available"
              ? { available_days: "", available_time: "", available_days_custom: "", available_time_custom: "" } : {}),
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
              <label>{label}{required || scheduleRequired ? " *" : ""}</label>
              {type === "textarea" ? (
                <textarea rows={4} required={required || scheduleRequired} value={values[name] || ""} onChange={set} />
              ) : type === "select" ? (
                <>
                  <select required={required || scheduleRequired} value={values[name] || ""} onChange={set}>
                    <option value="">Choose...</option>
                    {selectOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select>
                  {["available_days", "available_time"].includes(name) && values[name] === "Other" &&
                    <input type="text" required={scheduleRequired} aria-label={`Custom ${label.toLowerCase()}`}
                      placeholder={name === "available_days" ? "e.g. Monday, Wednesday, Friday" : "e.g. 10:00 AM-2:00 PM"}
                      value={values[`${name}_custom`] || ""}
                      onChange={(event) => setValues((current) => ({ ...current, [`${name}_custom`]: event.target.value }))} />}
                </>
              ) : type === "multiselect" ? (
                <div className="equipment-options">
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
          <button className="btn" type="button" onClick={openAdd}>
            {kind === "rooms" ? "Add room" : "Add campus information"}
          </button>
        </div> : <>
        <h3>{editing ? "Edit room" : "Add"}</h3>
        {kind === "rooms" && <p className="muted">Room IDs are assigned sequentially when you add a room.</p>}
        <form className="inline-form" style={{ width: "100%" }} onSubmit={save}>
          <div className="admin-dataset-form-grid">
            {fields.filter(([name]) => name !== "room_id"
              && (!["available_days", "available_time"].includes(name) || values.status === "Available"))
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
                    <div className="equipment-options">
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
              <h3>{kind === "rooms" ? "Room directory" : "Campus knowledge"}</h3>
              <p>{kind === "rooms"
                ? "Find a room by name, room ID, building, or floor. Select a row to edit it."
                : "Search campus topics, keywords, and answers."}</p>
            </div>
            <span className="dataset-count">{kind === "rooms" ? data.pagination?.total ?? rows.length : `${visibleRows.length} of ${rows.length}`}</span>
          </div>
          <div className={`dataset-toolbar${kind === "rooms" ? " dataset-room-filters" : ""}`}>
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
              <span className="sr-only">{kind === "rooms" ? "Search rooms" : "Search campus information"}</span>
              <input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }}
                placeholder={kind === "rooms" ? "Search room name or ID..." : "Search topics, keywords, or answers..."} />
            </label>
            {(search || roomFilter) && <button className="btn secondary dataset-clear" type="button"
              onClick={() => { setSearch(""); setRoomFilter(""); setPage(1); }}>Clear filters</button>}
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
                            <dd>{r[name] || "-"}</dd>
                          </div>
                        ))}
                    </dl>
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

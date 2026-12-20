"use client";

import React from "react";

export const ROLE_CATEGORY_PRESETS = [
  "Full-Stack Developer",
  "Python Developer",
  "Django Developer",
] as const;

export type EditableRecord = Record<string, unknown>;

interface ProfileSectionsEditorProps {
  education: EditableRecord[];
  onChangeEducation: (next: EditableRecord[]) => void;
  certifications: EditableRecord[];
  onChangeCertifications: (next: EditableRecord[]) => void;
  experience: EditableRecord[];
  onChangeExperience: (next: EditableRecord[]) => void;
  projects: EditableRecord[];
  onChangeProjects: (next: EditableRecord[]) => void;
}

function asString(val: unknown): string {
  return typeof val === "string" ? val : val == null ? "" : String(val);
}

function asList(val: unknown): string[] {
  return Array.isArray(val)
    ? val.map((item) => asString(item).trim()).filter(Boolean)
    : [];
}

function updateItem(
  list: EditableRecord[],
  index: number,
  patch: EditableRecord
): EditableRecord[] {
  return list.map((item, idx) => (idx === index ? { ...item, ...patch } : item));
}

function removeItem(list: EditableRecord[], index: number): EditableRecord[] {
  return list.filter((_, idx) => idx !== index);
}

const sectionBoxStyle: React.CSSProperties = {
  border: "1px solid var(--border)",
  borderRadius: 8,
  padding: 12,
  marginBottom: 12,
  background: "var(--surface-alt)",
};

const itemCardStyle: React.CSSProperties = {
  border: "1px solid var(--border)",
  borderRadius: 8,
  padding: 10,
  marginTop: 8,
  background: "var(--surface)",
};

export function RoleCategoryDatalist({ id = "role-category-presets" }: { id?: string }) {
  return (
    <datalist id={id}>
      {ROLE_CATEGORY_PRESETS.map((preset) => (
        <option key={preset} value={preset} />
      ))}
    </datalist>
  );
}

export function ProfileSectionsEditor({
  education,
  onChangeEducation,
  certifications,
  onChangeCertifications,
  experience,
  onChangeExperience,
  projects,
  onChangeProjects,
}: ProfileSectionsEditorProps) {
  return (
    <div style={{ marginTop: 12, marginBottom: 12 }}>
      {/* Education */}
      <div style={sectionBoxStyle}>
        <div className="card-header" style={{ marginBottom: 4 }}>
          <strong style={{ fontSize: 14 }}>Education ({education.length})</strong>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() =>
              onChangeEducation([
                ...education,
                { degree: "", institution: "", graduation_year: "", focus: "" },
              ])
            }
          >
            + Add Education
          </button>
        </div>
        {education.length === 0 && (
          <p className="muted" style={{ margin: "4px 0 0" }}>
            No education entries listed yet.
          </p>
        )}
        {education.map((edu, idx) => (
          <div key={idx} style={itemCardStyle}>
            <div className="form-grid">
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Degree / Program</label>
                <input
                  value={asString(edu.degree)}
                  onChange={(e) =>
                    onChangeEducation(
                      updateItem(education, idx, { degree: e.target.value })
                    )
                  }
                  placeholder="e.g., BS Computer Science"
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Institution</label>
                <input
                  value={asString(edu.institution)}
                  onChange={(e) =>
                    onChangeEducation(
                      updateItem(education, idx, { institution: e.target.value })
                    )
                  }
                  placeholder="University / Institute"
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Graduation / Status</label>
                <input
                  value={asString(edu.graduation_year)}
                  onChange={(e) =>
                    onChangeEducation(
                      updateItem(education, idx, { graduation_year: e.target.value })
                    )
                  }
                  placeholder="e.g., Expected 2028"
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Focus (Optional)</label>
                <input
                  value={asString(edu.focus)}
                  onChange={(e) =>
                    onChangeEducation(
                      updateItem(education, idx, { focus: e.target.value })
                    )
                  }
                  placeholder="e.g., Software Engineering"
                />
              </div>
            </div>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() => onChangeEducation(removeItem(education, idx))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      {/* Certifications */}
      <div style={sectionBoxStyle}>
        <div className="card-header" style={{ marginBottom: 4 }}>
          <strong style={{ fontSize: 14 }}>
            Certifications ({certifications.length})
          </strong>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() =>
              onChangeCertifications([
                ...certifications,
                { name: "", issuer: "", date: "" },
              ])
            }
          >
            + Add Certificate
          </button>
        </div>
        {certifications.length === 0 && (
          <p className="muted" style={{ margin: "4px 0 0" }}>
            No certifications listed yet.
          </p>
        )}
        {certifications.map((cert, idx) => (
          <div key={idx} style={itemCardStyle}>
            <div className="form-grid">
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Certificate Name</label>
                <input
                  value={asString(cert.name)}
                  onChange={(e) =>
                    onChangeCertifications(
                      updateItem(certifications, idx, { name: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Issuer</label>
                <input
                  value={asString(cert.issuer)}
                  onChange={(e) =>
                    onChangeCertifications(
                      updateItem(certifications, idx, { issuer: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Date</label>
                <input
                  value={asString(cert.date)}
                  onChange={(e) =>
                    onChangeCertifications(
                      updateItem(certifications, idx, { date: e.target.value })
                    )
                  }
                  placeholder="e.g., November 2026"
                />
              </div>
            </div>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() =>
                onChangeCertifications(removeItem(certifications, idx))
              }
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      {/* Experience */}
      <div style={sectionBoxStyle}>
        <div className="card-header" style={{ marginBottom: 4 }}>
          <strong style={{ fontSize: 14 }}>
            Experience &amp; Leadership ({experience.length})
          </strong>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() =>
              onChangeExperience([
                ...experience,
                {
                  title: "",
                  organization: "",
                  period: "",
                  type: "Work Experience",
                  highlights: [],
                },
              ])
            }
          >
            + Add Experience
          </button>
        </div>
        {experience.length === 0 && (
          <p className="muted" style={{ margin: "4px 0 0" }}>
            No paid employment listed — projects remain accurately labeled as
            projects and never claimed as work experience.
          </p>
        )}
        {experience.map((exp, idx) => (
          <div key={idx} style={itemCardStyle}>
            <div className="form-grid">
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Title / Role</label>
                <input
                  value={asString(exp.title)}
                  onChange={(e) =>
                    onChangeExperience(
                      updateItem(experience, idx, { title: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Organization / Team</label>
                <input
                  value={asString(exp.organization ?? exp.company)}
                  onChange={(e) =>
                    onChangeExperience(
                      updateItem(experience, idx, { organization: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Period</label>
                <input
                  value={asString(exp.period)}
                  onChange={(e) =>
                    onChangeExperience(
                      updateItem(experience, idx, { period: e.target.value })
                    )
                  }
                  placeholder="e.g., 2025 - 2026"
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Entry Type</label>
                <select
                  value={asString(exp.type) || "Work Experience"}
                  onChange={(e) =>
                    onChangeExperience(
                      updateItem(experience, idx, { type: e.target.value })
                    )
                  }
                >
                  <option value="Work Experience">Work Experience</option>
                  <option value="Internship">Internship</option>
                  <option value="Academic Leadership">Academic Leadership</option>
                  <option value="Volunteer">Volunteer</option>
                </select>
              </div>
            </div>
            <div className="field" style={{ marginBottom: 6 }}>
              <label>Highlights (one bullet per line)</label>
              <textarea
                rows={2}
                value={asList(exp.highlights).join("\n")}
                onChange={(e) =>
                  onChangeExperience(
                    updateItem(experience, idx, {
                      highlights: e.target.value
                        .split("\n")
                        .map((line) => line.trim())
                        .filter(Boolean),
                    })
                  )
                }
              />
            </div>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() => onChangeExperience(removeItem(experience, idx))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      {/* Projects */}
      <div style={sectionBoxStyle}>
        <div className="card-header" style={{ marginBottom: 4 }}>
          <strong style={{ fontSize: 14 }}>Projects ({projects.length})</strong>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() =>
              onChangeProjects([
                ...projects,
                {
                  name: "",
                  role: "Developer",
                  tech_stack: [],
                  description: "",
                  highlights: [],
                  url: "",
                  live_url: "",
                },
              ])
            }
          >
            + Add Project
          </button>
        </div>
        {projects.length === 0 && (
          <p className="muted" style={{ margin: "4px 0 0" }}>
            No projects listed yet.
          </p>
        )}
        {projects.map((proj, idx) => (
          <div key={idx} style={itemCardStyle}>
            <div className="form-grid">
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Project Name</label>
                <input
                  value={asString(proj.name)}
                  onChange={(e) =>
                    onChangeProjects(
                      updateItem(projects, idx, { name: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Your Role</label>
                <input
                  value={asString(proj.role)}
                  onChange={(e) =>
                    onChangeProjects(
                      updateItem(projects, idx, { role: e.target.value })
                    )
                  }
                  placeholder="e.g., Full-Stack Developer"
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>GitHub URL</label>
                <input
                  value={asString(proj.url)}
                  onChange={(e) =>
                    onChangeProjects(
                      updateItem(projects, idx, { url: e.target.value })
                    )
                  }
                />
              </div>
              <div className="field" style={{ marginBottom: 6 }}>
                <label>Live Demo URL</label>
                <input
                  value={asString(proj.live_url)}
                  onChange={(e) =>
                    onChangeProjects(
                      updateItem(projects, idx, { live_url: e.target.value })
                    )
                  }
                />
              </div>
            </div>
            <div className="field" style={{ marginBottom: 6 }}>
              <label>Technologies (comma-separated)</label>
              <input
                value={asList(proj.tech_stack).join(", ")}
                onChange={(e) =>
                  onChangeProjects(
                    updateItem(projects, idx, {
                      tech_stack: e.target.value
                        .split(",")
                        .map((s) => s.trim())
                        .filter(Boolean),
                    })
                  )
                }
                placeholder="Python, Django, PostgreSQL"
              />
            </div>
            <div className="field" style={{ marginBottom: 6 }}>
              <label>Description</label>
              <textarea
                rows={2}
                value={asString(proj.description)}
                onChange={(e) =>
                  onChangeProjects(
                    updateItem(projects, idx, { description: e.target.value })
                  )
                }
              />
            </div>
            <div className="field" style={{ marginBottom: 6 }}>
              <label>Highlights (one bullet per line)</label>
              <textarea
                rows={2}
                value={asList(proj.highlights).join("\n")}
                onChange={(e) =>
                  onChangeProjects(
                    updateItem(projects, idx, {
                      highlights: e.target.value
                        .split("\n")
                        .map((line) => line.trim())
                        .filter(Boolean),
                    })
                  )
                }
              />
            </div>
            <button
              type="button"
              className="btn btn-danger btn-sm"
              onClick={() => onChangeProjects(removeItem(projects, idx))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

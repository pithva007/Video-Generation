"use client";

import React, { useState, useMemo } from "react";
import { Project } from "../../types/api";
import { api } from "../../lib/api-client";
import { Search, Eye, Trash2, Video, Calendar, Clock, ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";

interface ProjectTableProps {
  initialProjects: Project[];
  onDeleteSuccess: () => void;
}

export function ProjectTable({ initialProjects, onDeleteSuccess }: ProjectTableProps) {
  const [projects, setProjects] = useState<Project[]>(initialProjects);
  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [isDeleting, setIsDeleting] = useState<string | null>(null);
  const pageSize = 20;

  // Sync state if props change
  React.useEffect(() => {
    setProjects(initialProjects);
  }, [initialProjects]);

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this project? All associated jobs and generated files will be purged.")) {
      return;
    }
    setIsDeleting(id);
    try {
      await api.projects.delete(id);
      setProjects(prev => prev.filter(p => p.id !== id));
      onDeleteSuccess();
    } catch (err) {
      alert("Failed to delete project. Please try again.");
    } finally {
      setIsDeleting(null);
    }
  };

  // Filter projects based on client-side search query
  const filteredProjects = useMemo(() => {
    return projects.filter(p => 
      p.title.toLowerCase().includes(search.toLowerCase()) ||
      p.script.toLowerCase().includes(search.toLowerCase())
    );
  }, [projects, search]);

  // Paginated partition
  const totalPages = Math.ceil(filteredProjects.length / pageSize);
  const paginatedProjects = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return filteredProjects.slice(start, start + pageSize);
  }, [filteredProjects, currentPage]);

  const formatDate = (dateStr: string) => {
    return new Date(dateStr).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric"
    });
  };

  return (
    <div className="space-y-4">
      {/* Search Input bar */}
      <div className="relative max-w-md">
        <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-text-muted" />
        <input
          type="text"
          placeholder="Search projects..."
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setCurrentPage(1); // Reset page index on typing
          }}
          className="w-full rounded-chip border border-border bg-surface px-10 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent"
        />
      </div>

      {/* Projects Table grid */}
      <div className="rounded-card border border-border bg-surface overflow-hidden">
        {paginatedProjects.length === 0 ? (
          <div className="flex flex-col items-center justify-center p-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-surface-raised border border-border text-text-secondary mb-4">
              <Video className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold text-text-primary">No projects found</h3>
            <p className="text-xs text-text-secondary mt-1 max-w-sm">
              {search ? "No projects match your current search query." : "You haven't generated any videos in this workspace yet."}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="border-b border-border bg-surface-raised font-mono text-[9px] font-normal uppercase tracking-[.1em] text-text-muted">
                <tr>
                  <th className="px-6 py-4">Title</th>
                  <th className="px-6 py-4">Duration</th>
                  <th className="px-6 py-4">Aspect Ratio</th>
                  <th className="px-6 py-4">Style</th>
                  <th className="px-6 py-4">Created Date</th>
                  <th className="px-6 py-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {paginatedProjects.map((project) => (
                  <tr key={project.id} className="hover:bg-surface-raised/40 transition-colors">
                    <td className="px-6 py-4 font-semibold text-text-primary">
                      {project.title}
                    </td>
                    <td className="px-6 py-4 text-text-secondary">
                      <div className="flex items-center gap-1">
                        <Clock className="h-3.5 w-3.5" />
                        <span>{project.duration}s</span>
                      </div>
                    </td>
                    <td className="px-6 py-4 text-text-secondary font-mono">
                      {project.aspect_ratio}
                    </td>
                    <td className="px-6 py-4 text-text-secondary capitalize">
                      {project.style}
                    </td>
                    <td className="px-6 py-4 text-text-secondary">
                      <div className="flex items-center gap-1">
                        <Calendar className="h-3.5 w-3.5" />
                        <span>{formatDate(project.created_at)}</span>
                      </div>
                    </td>
                    <td className="px-6 py-4 text-right whitespace-nowrap">
                      <div className="flex items-center justify-end gap-3">
                        {/* View project/job Link */}
                        <Link
                          href={`/projects/${project.id}`}
                          className="flex items-center gap-1 rounded border border-border bg-surface-raised px-2.5 py-1 text-[11px] font-medium text-text-secondary transition-colors hover:text-text-primary hover:bg-surface"
                        >
                          <Eye className="h-3 w-3" />
                          <span>View</span>
                        </Link>
                        
                        {/* Delete button */}
                        <button
                          onClick={() => handleDelete(project.id)}
                          disabled={isDeleting === project.id}
                          className="flex items-center justify-center rounded p-1 text-text-muted transition-colors hover:text-error disabled:opacity-50"
                          title="Delete Project"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination Footer */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-border bg-transparent pt-4">
          <div className="text-xs text-text-secondary">
            Showing <span className="font-semibold">{Math.min(filteredProjects.length, (currentPage - 1) * pageSize + 1)}</span> to{" "}
            <span className="font-semibold">{Math.min(filteredProjects.length, currentPage * pageSize)}</span> of{" "}
            <span className="font-semibold">{filteredProjects.length}</span> projects
          </div>
          
          <div className="flex items-center gap-2">
            <button
              onClick={() => setCurrentPage(prev => Math.max(1, prev - 1))}
              disabled={currentPage === 1}
              className="flex h-8 w-8 items-center justify-center rounded border border-border bg-surface transition-colors hover:bg-surface-raised disabled:opacity-30"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <span className="text-xs font-semibold text-text-primary">
              Page {currentPage} of {totalPages}
            </span>
            <button
              onClick={() => setCurrentPage(prev => Math.min(totalPages, prev + 1))}
              disabled={currentPage === totalPages}
              className="flex h-8 w-8 items-center justify-center rounded border border-border bg-surface transition-colors hover:bg-surface-raised disabled:opacity-30"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

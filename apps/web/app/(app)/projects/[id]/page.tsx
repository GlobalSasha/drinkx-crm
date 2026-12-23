"use client";
import { use } from "react";
import { ProjectPage } from "@/components/projects/ProjectPage";

export default function ProjectRoute({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <ProjectPage key={id} projectId={id} />;
}

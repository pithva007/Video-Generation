import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api-client";
import { Job } from "../types/api";

export function useJobPolling(jobId: string) {
  return useQuery<Job>({
    queryKey: ["job", jobId],
    queryFn: () => api.jobs.get(jobId),
    refetchInterval: (query) => {
      const job = query.state.data;
      if (!job) return 3000;
      
      const isTerminal = job.status === "completed" || job.status === "failed";
      return isTerminal ? false : 3000;
    },
  });
}

import { MutationCache, QueryClient } from "@tanstack/react-query";
import { showActionError } from "@/lib/store/error-toast";

declare module "@tanstack/react-query" {
  interface Register {
    mutationMeta: {
      /** «Не удалось …», без точки. Ставьте действиям, у которых экран сам
       *  не показывает ошибку, — иначе отказ сервера останется незамеченным. */
      errorMessage?: string;
    };
  }
}

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: 30_000, refetchOnWindowFocus: false },
    },
    mutationCache: new MutationCache({
      onError: (error, _variables, _context, mutation) => {
        const message = mutation.meta?.errorMessage;
        if (message) showActionError(message, error);
      },
    }),
  });
}

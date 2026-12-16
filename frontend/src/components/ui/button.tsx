// Adapted shadcn/ui New York Button (MIT), using local design tokens.
import * as React from "react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
const buttonVariants = cva(
  "btn inline-flex items-center justify-center gap-2 font-medium disabled:pointer-events-none disabled:opacity-50 focus-visible:ring-2",
  {
    variants: {
      variant: {
        default: "primary",
        outline: "outline-btn",
        destructive: "danger",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
function Button({
  className,
  variant,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "button";
  return (
    <Comp
      data-slot="button"
      className={cn(buttonVariants({ variant, className }))}
      {...props}
    />
  );
}
export { Button, buttonVariants };

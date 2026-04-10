import './globals.css';
import type { Metadata } from 'next';
import { Sidebar } from '@/components/Sidebar';
import { QueryProvider } from '@/lib/queryClient';

export const metadata: Metadata = {
  title: 'India YouTube Analytics',
  description: 'Analytics dashboard tracking India\'s YouTube ecosystem',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <QueryProvider>
          <div className="flex min-h-screen">
            <Sidebar />
            <main className="flex-1 ml-64 p-8">{children}</main>
          </div>
        </QueryProvider>
      </body>
    </html>
  );
}

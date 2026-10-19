'use client';

import { useEffect } from 'react';
import Link from 'next/link';
import { useProductionStore } from '@/stores/productionStore';
import { useFrameStore } from '@/stores/frameStore';
import { useReferenceStore } from '@/stores/referenceStore';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Film, Image, Users, ArrowRight, Plus } from 'lucide-react';

export default function Dashboard() {
  const { productions, fetchProductions, isLoading: prodLoading } = useProductionStore();
  const { frames } = useFrameStore();
  const { references } = useReferenceStore();

  useEffect(() => {
    fetchProductions();
    // References are now project-scoped, so we don't fetch them globally
  }, [fetchProductions]);

  const stats = [
    {
      name: 'Productions',
      value: productions.length,
      icon: Film,
      href: '/productions',
      color: 'bg-blue-500',
    },
    {
      name: 'Frames',
      value: frames.length,
      icon: Image,
      href: '/frames',
      color: 'bg-green-500',
    },
    {
      name: 'References',
      value: references.length,
      icon: Users,
      href: '/references',
      color: 'bg-purple-500',
    },
  ];

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Welcome Section */}
      <div className="bg-gradient-to-r from-primary-600 to-accent-600 rounded-2xl p-8 text-white">
        <h1 className="text-3xl font-bold mb-2">Image Continuity Blender</h1>
        <p className="text-primary-100 mb-6 max-w-2xl">
          Detect and correct visual inconsistencies in AI-generated film sequences 
          using dual-model analysis and single-pass editing.
        </p>
        <div className="flex gap-3">
          <Link href="/productions">
            <Button variant="secondary" size="lg">
              <Plus className="w-5 h-5 mr-2" />
              New Production
            </Button>
          </Link>
          <Link href="/frames">
            <Button variant="ghost" size="lg" className="text-white hover:bg-white/10">
              Upload Frames
              <ArrowRight className="w-5 h-5 ml-2" />
            </Button>
          </Link>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-3 gap-6">
        {stats.map((stat) => (
          <Link key={stat.name} href={stat.href}>
            <Card className="hover:shadow-lg transition-shadow cursor-pointer">
              <CardContent className="p-6">
                <div className="flex items-center gap-4">
                  <div className={`p-3 rounded-xl ${stat.color}`}>
                    <stat.icon className="w-6 h-6 text-white" />
                  </div>
                  <div>
                    <p className="text-sm text-gray-500">{stat.name}</p>
                    <p className="text-2xl font-bold text-gray-900">{stat.value}</p>
                  </div>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      {/* Recent Productions */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            <span>Recent Productions</span>
            <Link href="/productions">
              <Button variant="ghost" size="sm">
                View All
                <ArrowRight className="w-4 h-4 ml-1" />
              </Button>
            </Link>
          </CardTitle>
        </CardHeader>
        <CardContent>
          {productions.length === 0 ? (
            <div className="text-center py-8 text-gray-500">
              <Film className="w-12 h-12 mx-auto mb-3 text-gray-300" />
              <p>No productions yet</p>
              <p className="text-sm">Create your first production to get started</p>
            </div>
          ) : (
            <div className="space-y-3">
              {productions.slice(0, 5).map((prod) => (
                <Link
                  key={prod.id}
                  href={`/productions/${prod.id}`}
                  className="flex items-center justify-between p-4 rounded-lg hover:bg-gray-50 transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 bg-primary-100 rounded-lg flex items-center justify-center">
                      <Film className="w-5 h-5 text-primary-600" />
                    </div>
                    <div>
                      <p className="font-medium text-gray-900">{prod.name}</p>
                      <p className="text-sm text-gray-500">{prod.description || 'No description'}</p>
                    </div>
                  </div>
                  <ArrowRight className="w-5 h-5 text-gray-400" />
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Workflow Guide */}
      <Card>
        <CardHeader>
          <CardTitle>Workflow</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-4 gap-4">
            {[
              { step: 1, title: 'Upload', desc: 'Script + References + Frames' },
              { step: 2, title: 'Analyze', desc: 'Dual-model comparison' },
              { step: 3, title: 'Review', desc: 'Discrepancy detection' },
              { step: 4, title: 'Execute', desc: 'Single-pass editing' },
            ].map((item) => (
              <div key={item.step} className="text-center p-4">
                <div className="w-10 h-10 bg-primary-100 text-primary-600 rounded-full flex items-center justify-center mx-auto mb-3 font-bold">
                  {item.step}
                </div>
                <h4 className="font-medium text-gray-900">{item.title}</h4>
                <p className="text-sm text-gray-500">{item.desc}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

